"""Asynchronous Qt HTTP transport for OpenAI-compatible Chat Completions (cloud & local)."""
import json
from urllib.parse import urlsplit
from PySide6.QtCore import QByteArray,QObject,QTimer,QUrl,Signal
from PySide6.QtNetwork import QNetworkAccessManager,QNetworkReply,QNetworkRequest
from .chat_core import CompletionParser,http_error,is_local_endpoint,request_body


class ChatClient(QObject):
    chunk=Signal(str)
    thinking=Signal()
    completed=Signal(str,str)
    tool_calls_ready=Signal(str,object,str)
    failed=Signal(str)
    stopped=Signal(str)

    def __init__(self,parent=None):
        super().__init__(parent);self.manager=QNetworkAccessManager(self);self.reply=None
        self.timeout=QTimer(self);self.timeout.setSingleShot(True);self.timeout.timeout.connect(self._timed_out)
        self.parser=None;self.body=b'';self.cancelled=False;self.problem='';self.probe=False
        self._finishing=False;self._retry_without_tools=None

    @property
    def busy(self):return self.reply is not None

    def start(self,config,key,messages,purpose='chat',probe=False,tools=None):
        if self.busy:return False
        endpoint=config.validate()
        token=str(key or '').strip()
        local=is_local_endpoint(config.base_url)
        if not token and not local:
            raise ValueError('请先在模型配置中填写 API Key，或切换到本地 Ollama / LM Studio。')
        request=QNetworkRequest(QUrl(endpoint))
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader,'application/json')
        request.setRawHeader(b'Accept',b'application/json' if probe else b'text/event-stream')
        if token:
            request.setRawHeader(b'Authorization',b'Bearer '+token.encode('utf-8'))
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setTransferTimeout(60000)
        self.parser=CompletionParser();self.body=b'';self.cancelled=False;self.problem='';self.probe=probe
        self._retry_without_tools=(config,token,messages,purpose) if (tools and purpose=='chat' and not probe) else None
        payload=request_body(config,messages,purpose=purpose,probe=probe,tools=tools)
        reply=self.manager.post(request,QByteArray(json.dumps(payload,ensure_ascii=False).encode('utf-8')))
        self.reply=reply
        reply.readyRead.connect(lambda:self._read(reply))
        reply.finished.connect(lambda:self._finished(reply))
        self.timeout.start(240000 if config.thinking and not probe else 120000)
        return True

    def _read(self,reply):
        if reply is not self.reply:return
        data=bytes(reply.readAll())
        if not data:return
        status=reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        content_type=bytes(reply.rawHeader('Content-Type')).lower()
        if status!=200 or self.probe or b'application/json' in content_type:
            self.body+=data
            if len(self.body)>2*1024*1024:self.problem='服务返回的数据过大。';reply.abort()
            return
        try:
            before=self.parser.reasoning;part=self.parser.feed(data)
            if part:self.chunk.emit(part)
            if not before and self.parser.reasoning:self.thinking.emit()
        except ValueError as error:self.problem=str(error);reply.abort()

    def _finished(self,reply):
        if reply is not self.reply or self._finishing:return
        self._finishing=True
        self._read(reply);self.timeout.stop()
        status=reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        network_error=reply.error();self.reply=None
        answer=self.parser.answer;reason=self.parser.finish_reason or 'stop'
        error=self.problem
        if self.cancelled:result=('stopped',answer)
        elif error:result=('failed',error)
        elif isinstance(status,int) and status!=200:
            if status in {400,422} and self._retry_without_tools is not None:
                fallback=self._retry_without_tools;self._retry_without_tools=None
                reply.deleteLater();self._finishing=False
                self.start(fallback[0],fallback[1],fallback[2],fallback[3],probe=False,tools=None)
                return
            result=('failed','接口发生重定向，请直接填写最终的服务地址。' if 300<=status<400 else http_error(status))
        else:
            try:
                if self.body:
                    self.parser._payload(self.body);self.parser.done=True
                else:
                    part=self.parser.finish()
                    if part:self.chunk.emit(part)
                answer=self.parser.answer;reason=self.parser.finish_reason or 'stop'
                calls=self.parser.tool_calls
                if network_error!=QNetworkReply.NetworkError.NoError and not self.parser.done:
                    raise ValueError('网络连接中断或无法连接，请检查网络、代理与服务地址后重试。')
                if not self.parser.done and self.parser.finish_reason is None:raise ValueError('回答传输中断，已保留收到的部分，可重新发送。')
                if calls:
                    result=('tool_calls',(answer,calls,self.parser.reasoning_text))
                elif not answer.strip():
                    raise ValueError('模型没有返回可显示的回答，请重试或调整模型设置。')
                else:
                    result=('completed',(answer,reason))
            except ValueError as error:result=('failed',str(error))
        self._retry_without_tools=None
        reply.deleteLater()
        self._finishing=False
        kind,payload=result
        if kind=='completed':self.completed.emit(*payload)
        elif kind=='tool_calls':self.tool_calls_ready.emit(*payload)
        elif kind=='stopped':self.stopped.emit(payload)
        else:self.failed.emit(payload)

    def stop(self):
        if self.reply is not None:self.cancelled=True;self.reply.abort()

    def _timed_out(self):
        if self.reply is not None:self.problem='等待模型回答超时，已保留收到的内容。请稍后重试。';self.reply.abort()


class LocalModelProbe(QObject):
    """Non-blocking loopback scanner for running Ollama / LM Studio / llama.cpp servers."""

    discovered = Signal(object)  # list of {'label': str, 'base_url': str, 'models': list[str]}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.manager = QNetworkAccessManager(self)
        self._pending = {}
        self._results = []

    @property
    def busy(self):
        return bool(self._pending)

    def scan(self, custom_base=''):
        self.cancel()
        self._results = []
        targets = [
            ('Ollama', 'http://127.0.0.1:11434/api/tags', 'http://127.0.0.1:11434/v1', 'ollama'),
            ('LM Studio', 'http://127.0.0.1:1234/v1/models', 'http://127.0.0.1:1234/v1', 'openai'),
            ('llama.cpp', 'http://127.0.0.1:8080/v1/models', 'http://127.0.0.1:8080/v1', 'openai'),
        ]
        if custom_base and is_local_endpoint(custom_base):
            parsed = urlsplit(custom_base.strip())
            origin = f'{parsed.scheme}://{parsed.netloc}'
            known = {t[2] for t in targets}
            candidate = f'{origin}/v1'
            if candidate not in known:
                targets.insert(0, ('本地服务', f'{origin}/v1/models', candidate, 'openai'))
        for label, probe_url, base_url, kind in targets:
            req = QNetworkRequest(QUrl(probe_url))
            req.setTransferTimeout(1500)
            reply = self.manager.get(req)
            self._pending[reply] = (label, base_url, kind)
            reply.finished.connect(lambda r=reply: self._done(r))

    def _done(self, reply):
        meta = self._pending.pop(reply, None)
        if meta is None:
            reply.deleteLater()
            return
        label, base_url, kind = meta
        try:
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            if reply.error() == QNetworkReply.NetworkError.NoError and status == 200:
                payload = json.loads(bytes(reply.readAll()).decode('utf-8', errors='replace'))
                models = []
                if kind == 'ollama' and isinstance(payload, dict):
                    for item in payload.get('models') or ():
                        name = str(item.get('name') or '').strip()
                        if name:
                            models.append(name)
                elif isinstance(payload, dict):
                    for item in payload.get('data') or ():
                        name = str(item.get('id') or '').strip()
                        if name:
                            models.append(name)
                if models:
                    self._results.append({'label': label, 'base_url': base_url, 'models': models})
        except (ValueError, TypeError, AttributeError):
            pass
        finally:
            reply.deleteLater()
        if not self._pending:
            self.discovered.emit(list(self._results))

    def cancel(self):
        for reply in list(self._pending):
            self._pending.pop(reply, None)
            reply.abort()
            reply.deleteLater()
