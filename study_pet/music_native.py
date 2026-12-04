"""Window-scoped playback control for QQ Music clients without SMTC."""
import asyncio
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import sys
import time

from .music_core import MusicState,clean_text
from .playback_meter import GUID,PlaybackMeter,_method,_release


@dataclass(frozen=True)
class PlayerWindow:
    daemon: int
    pid: int
    title: str
    player: int

    @property
    def token(self):
        return f'qq-native:{self.pid}:{self.daemon}:{self.player}'


class NativeQQMusic:
    """All window discovery and audio queries run on the music worker thread."""
    def __init__(self):
        self.meter=PlaybackMeter()
        self.meter.start()
        self.last_token = ''
        self.last_sound = float('-inf')

    @staticmethod
    def find_window():
        if sys.platform!='win32':return None
        user=ctypes.WinDLL('user32');kernel=ctypes.WinDLL('kernel32')
        user.GetClassNameW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
        user.GetWindowTextW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
        user.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.QueryFullProcessImageNameW.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        found=[]
        @ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
        def visit(hwnd,param):
            name=ctypes.create_unicode_buffer(256)
            user.GetClassNameW(hwnd,name,len(name))
            if name.value!='QQMusic_Daemon_Wnd':return True
            pid=wintypes.DWORD();user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            handle=kernel.OpenProcess(0x1000,False,pid.value)
            if not handle:return True
            try:
                path=ctypes.create_unicode_buffer(32768);size=wintypes.DWORD(len(path))
                if not kernel.QueryFullProcessImageNameW(handle,0,path,ctypes.byref(size)):return True
                if path.value.replace('/','\\').rsplit('\\',1)[-1].casefold()!='qqmusic.exe':return True
                title=ctypes.create_unicode_buffer(1024);user.GetWindowTextW(hwnd,title,len(title))
                found.append((hwnd,pid.value,clean_text(title.value,512)))
            finally:kernel.CloseHandle(handle)
            return True
        user.EnumWindows.argtypes=[type(visit),wintypes.LPARAM]
        user.EnumWindows(visit,0)
        if not found:
            return None
        daemon, pid, title = found[0]
        # QQ Music gives the main player and its daemon the same track caption.
        # Other TXGuiFoundation windows include menus and notification popups.
        player = 0
        if title:
            @type(visit)
            def match_player(hwnd, param):
                nonlocal player
                owner = wintypes.DWORD()
                user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if owner.value != pid:
                    return True
                name = ctypes.create_unicode_buffer(256)
                user.GetClassNameW(hwnd, name, len(name))
                if name.value != 'TXGuiFoundation':
                    return True
                caption = ctypes.create_unicode_buffer(1024)
                user.GetWindowTextW(hwnd, caption, len(caption))
                if clean_text(caption.value, 512) != title:
                    return True
                player = hwnd
                return False

            user.EnumWindows(match_player, 0)
        return PlayerWindow(daemon, pid, title, player)

    def audio_active(self,pid):
        if not self.meter._initialized:return None
        pointers=[]
        def pointer():
            value=ctypes.c_void_p();pointers.append(value);return value
        def checked(result):
            if result<0:raise OSError('Audio session query failed')
        try:
            enumerator=pointer();devices=pointer()
            ole=self.meter._ole
            ole.CoCreateInstance.argtypes=[ctypes.POINTER(GUID),ctypes.c_void_p,wintypes.DWORD,
                ctypes.POINTER(GUID),ctypes.POINTER(ctypes.c_void_p)]
            ole.CoCreateInstance.restype=ctypes.c_long
            checked(ole.CoCreateInstance(ctypes.byref(GUID('BCDE0395-E52F-467C-8E3D-C4579291692E')),None,1,
                ctypes.byref(GUID('A95664D2-9614-4F35-A746-DE8DB63617E6')),ctypes.byref(enumerator)))
            # Inspect every active render device, including non-default outputs.
            checked(_method(enumerator,3,ctypes.c_long,ctypes.c_int,wintypes.DWORD,
                ctypes.POINTER(ctypes.c_void_p))(enumerator,0,1,ctypes.byref(devices)))
            count=wintypes.UINT()
            checked(_method(devices,3,ctypes.c_long,ctypes.POINTER(wintypes.UINT))(devices,ctypes.byref(count)))
            for index in range(count.value):
                device=pointer();manager=pointer();sessions=pointer()
                if _method(devices,4,ctypes.c_long,wintypes.UINT,ctypes.POINTER(ctypes.c_void_p))(
                        devices,index,ctypes.byref(device)) < 0:
                    continue
                result=_method(device,3,ctypes.c_long,ctypes.POINTER(GUID),wintypes.DWORD,ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_void_p))(device,ctypes.byref(GUID('77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F')),1,None,ctypes.byref(manager))
                if result<0:continue
                if _method(manager,5,ctypes.c_long,ctypes.POINTER(ctypes.c_void_p))(manager,ctypes.byref(sessions)) < 0:
                    continue
                total=ctypes.c_int()
                if _method(sessions,3,ctypes.c_long,ctypes.POINTER(ctypes.c_int))(sessions,ctypes.byref(total)) < 0:
                    continue
                for item in range(total.value):
                    session=pointer();extended=pointer()
                    if _method(sessions,4,ctypes.c_long,ctypes.c_int,ctypes.POINTER(ctypes.c_void_p))(
                            sessions,item,ctypes.byref(session)) < 0:
                        continue
                    if _method(session,0,ctypes.c_long,ctypes.POINTER(GUID),ctypes.POINTER(ctypes.c_void_p))(
                            session,ctypes.byref(GUID('BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D')),ctypes.byref(extended)) < 0:
                        continue
                    owner=wintypes.DWORD();state=ctypes.c_int()
                    if _method(extended,14,ctypes.c_long,ctypes.POINTER(wintypes.DWORD))(extended,ctypes.byref(owner)) < 0:
                        continue
                    if owner.value!=pid:continue
                    if _method(session,3,ctypes.c_long,ctypes.POINTER(ctypes.c_int))(session,ctypes.byref(state)) < 0:
                        continue
                    if state.value == 1:
                        # QQ Music can keep its WASAPI stream open while paused.
                        meter = pointer()
                        if _method(session, 0, ctypes.c_long, ctypes.POINTER(GUID),
                            ctypes.POINTER(ctypes.c_void_p))(session,
                            ctypes.byref(GUID('C02216F6-8C67-4B5B-9D00-D008E73E0064')), ctypes.byref(meter)) < 0:
                            continue
                        peak = ctypes.c_float()
                        if _method(meter, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_float))(meter, ctypes.byref(peak)) < 0:
                            continue
                        if peak.value > 0.00001:
                            return True
            return False
        except (OSError,ValueError,AttributeError,ctypes.ArgumentError):return None
        finally:
            for value in reversed(pointers):_release(value)

    def snapshot(self):
        window=self.find_window()
        if not window:
            self.last_token = ''
            return MusicState(message='未发现 QQ 音乐，请先打开客户端并选择歌曲')
        title,separator,artist=window.title.rpartition(' - ')
        if not separator:title=window.title;artist=''
        if self.last_token != window.token:
            self.last_token = window.token
            self.last_sound = float('-inf')
        active = self.audio_active(window.pid)
        now = time.monotonic()
        if active:
            self.last_sound = now
        elif active is False and now - self.last_sound < 2:
            active = True
        status='playing' if active else 'paused' if active is False else 'stopped'
        return MusicState(session_id=window.token,title=title or 'QQ 音乐',artist=artist,
            status=status,can_toggle=bool(window.player),
            message='QQ 音乐 · '+('播放中' if active else '已暂停' if active is False else '播放状态未知'))

    @staticmethod
    def send_toggle(window):
        user = ctypes.WinDLL('user32', use_last_error=True)
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(window.player, ctypes.byref(owner))
        if owner.value != window.pid:
            return False
        post = user.PostMessageW
        post.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        post.restype = wintypes.BOOL
        # Deliver Space to the player's own window without changing keyboard focus.
        return bool(post(window.player, 0x0100, 0x20, 0x00390001)
                    and post(window.player, 0x0101, 0x20, 0xC0390001))

    async def toggle(self, token):
        before = self.snapshot()
        window = self.find_window()
        if not window or token != before.session_id or token != window.token:
            return False, 'QQ 音乐会话已变化，请重试。'
        if not window.player or not self.send_toggle(window):
            return False, '无法向 QQ 音乐窗口发送播放命令。'
        target = 'paused' if before.status == 'playing' else 'playing'
        deadline = time.monotonic() + 6
        # During fade-in the client can ignore a second Space after audio first appears.
        if target == 'playing':
            await asyncio.sleep(1.3)
        while time.monotonic() < deadline:
            await asyncio.sleep(0.2)
            state = self.snapshot()
            if state.session_id != token:
                return False, 'QQ 音乐会话已变化，请重试。'
            if state.status == target:
                return True, ''
        return False, '已发送命令，暂未确认 QQ 音乐的播放状态。'

    def close(self):self.meter.close()
