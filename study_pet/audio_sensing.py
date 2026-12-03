"""Opt-in, local microphone analysis for a conservative sigh candidate.

Raw audio lives briefly in bounded capture buffers and is never persisted.
The detector classifies sounds, not the user's emotion or need for help.
"""
from dataclasses import dataclass
import math
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Thread
import time

import numpy as np
from PySide6.QtCore import QObject, Qt, Signal, Slot


MODEL_PATH = Path(__file__).resolve().parents[1] / 'assets' / 'models' / 'yamnet.tflite'
WINDOW_SECONDS = 0.975
COMPETING_LABELS = (
    'Speech', 'Child speech, kid speaking', 'Speech synthesizer',
    'Hubbub, speech noise, speech babble', 'Singing', 'Music',
    'Breathing', 'Wheeze', 'Snoring', 'Sniff', 'Cough', 'Throat clearing',
    'Sneeze', 'Laughter', 'Computer keyboard', 'Wind', 'Silence',
)
STRONG_COMPETITORS = tuple(label for label in COMPETING_LABELS if label not in
    {'Breathing', 'Wheeze', 'Sniff', 'Wind', 'Silence'})
HOP_SECONDS = 0.25


@dataclass(frozen=True)
class SighCandidate:
    timestamp: float
    score: float
    acoustic_ok: bool = True
    playback_active: bool = False


@dataclass(frozen=True)
class AcousticCue:
    rms: float
    crest_factor: float
    zcr: float
    spectral_flatness: float
    breath_like: bool


def acoustic_sigh_profile(samples, rate, noise_floor=0.003):
    """Cheap physical rejection; the classifier still decides what sound it is."""
    x=np.asarray(samples,dtype=np.float32).reshape(-1)
    if not x.size or rate<=0 or not np.isfinite(x).all():return AcousticCue(0.,0.,0.,0.,False)
    rms=float(np.sqrt(np.mean(x*x)));crest=float(np.max(np.abs(x))/max(rms,1e-8))
    zcr=float(np.mean(np.signbit(x[1:])!=np.signbit(x[:-1]))) if x.size>1 else 0.
    spectrum=np.abs(np.fft.rfft(x*np.hanning(x.size)))**2
    freq=np.fft.rfftfreq(x.size,1/rate)
    band=spectrum[(freq>=500)&(freq<=3500)]
    flatness=float(np.exp(np.mean(np.log(band+1e-12)))/(np.mean(band)+1e-12)) if band.size else 0.
    okay=(usable_signal(x) and rms>=max(0.003,noise_floor*1.5) and crest<=9.
          and 0.015<=zcr<=0.7 and flatness>=0.025)
    return AcousticCue(rms,crest,zcr,flatness,bool(okay))


def usable_signal(samples):
    """Discard silence, negligible variation, and saturated PCM."""
    return (samples.size > 0 and np.isfinite(samples).all()
            and np.std(samples) >= 0.003
            and np.mean(np.abs(samples) >= 0.995) < 0.025)


class SighGate:
    """Require overlapping confirmations and deduplicate sustained sounds."""

    def __init__(self):
        self._previous = None
        self._last_emission = -math.inf
        self._in_event = False

    def interrupt(self):
        self._previous = None
        self._in_event = False

    def observe(self, scores, timestamp, *, acoustic=None, playback_active=False, sensitivity='balanced'):
        score = scores.get('Sigh', 0.0)
        strong=max(scores.get(label,0.) for label in STRONG_COMPETITORS)
        breathing=scores.get('Breathing',0.)
        if acoustic is not None and not acoustic.breath_like:
            self.interrupt();return None
        if playback_active:
            positive=score>=0.65 and score>=strong+0.22 and score>=breathing+0.05
        elif sensitivity=='sensitive' and acoustic is not None:
            positive=(score>=0.32 and score+0.35*breathing>=0.48
                      and score>=strong+0.12)
        elif sensitivity=='conservative':
            positive=score>=0.55 and score>=max(strong,breathing)+0.18
        elif acoustic is not None:
            positive=(score>=0.43 and score>=strong+0.12
                      and score+0.2*breathing>=0.50)
        else:
            positive=score>=0.45 and score>=strong+0.12 and score>=breathing+0.12
        if not (positive and score<=1.0):
            self.interrupt()
            return None
        previous = self._previous
        self._previous = SighCandidate(timestamp, score)
        if previous is None or not 0 < timestamp - previous.timestamp <= 1.2:
            self._in_event = False
            return None
        if self._in_event:
            return None
        self._in_event = True
        if timestamp - self._last_emission >= 15.0:
            self._last_emission = timestamp
            return SighCandidate(timestamp, min(score, previous.score),True,playback_active)
        return None


class YAMNet:
    def __init__(self, model_path=MODEL_PATH):
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.audio import AudioClassifier, AudioClassifierOptions
        from mediapipe.tasks.python.components.containers.audio_data import AudioData

        self._audio_data = AudioData
        options = AudioClassifierOptions(
            base_options=BaseOptions(model_asset_buffer=Path(model_path).read_bytes()),
            category_allowlist=['Sigh', *COMPETING_LABELS],
        )
        self._classifier = AudioClassifier.create_from_options(options)

    def scores(self, samples, rate):
        audio = self._audio_data.create_from_array(samples, rate)
        results = self._classifier.classify(audio)
        if not results or not results[0].classifications:
            return {}
        return {category.category_name: category.score
                for category in results[0].classifications[0].categories}

    def close(self):
        self._classifier.close()


def _input_format(sounddevice):
    device = sounddevice.query_devices(kind='input')
    rate = round(device['default_samplerate'])
    channels = min(2, device['max_input_channels'])
    for candidate_rate, candidate_channels in dict.fromkeys(((16000, 1), (rate, 1), (rate, channels))):
        try:
            sounddevice.check_input_settings(channels=candidate_channels, dtype='float32',
                                             samplerate=candidate_rate)
        except sounddevice.PortAudioError:
            continue
        return candidate_rate, candidate_channels
    raise RuntimeError('Unsupported microphone input format')


def _listen(stop, report, *, sensitivity='balanced', playback_probe=None,
            personal_sigh=None):
    """Run on a worker; the PortAudio callback only moves bounded PCM chunks."""
    try:
        import sounddevice
        model = YAMNet()
    except (ImportError, OSError, RuntimeError, ValueError):
        report('error', '音频感知无法加载本地模型。请检查程序安装。')
        return

    from .playback_meter import PlaybackMeter
    meter=PlaybackMeter()
    probe=playback_probe or meter.peak
    chunks = Queue(maxsize=5)  # 0.5 s at the 0.1 s callback block size.
    interrupted = Event()

    def captured(data, _frames, _clock_info, status):
        if stop.is_set():
            raise sounddevice.CallbackAbort
        if status:
            interrupted.set()
            return
        try:
            chunks.put_nowait((time.monotonic(), bytes(data)))
        except Full:
            interrupted.set()

    try:
        if stop.is_set():
            return
        rate, channels = _input_format(sounddevice)
        window_frames = round(rate * WINDOW_SECONDS)
        hop_frames = round(rate * HOP_SECONDS)
        samples = np.empty(0, dtype=np.float32)
        gate = SighGate()
        noise_floor=0.003;last_probe=-math.inf;last_playback=-math.inf;playback_state=None
        personal_samples=np.empty(0,dtype=np.float32);last_personal=-math.inf
        meter.start()
        try:
            with sounddevice.RawInputStream(samplerate=rate, channels=channels, dtype='float32',
                                            blocksize=round(rate * 0.1), callback=captured):
                report('listening', None)
                last_audio = time.monotonic()
                while not stop.is_set():
                    if interrupted.is_set():
                        interrupted.clear()
                        samples = np.empty(0, dtype=np.float32)
                        personal_samples = np.empty(0, dtype=np.float32)
                        gate.interrupt()
                        # Drop contaminated continuity and let fresh chunks start a new window.
                        for _ in range(chunks.maxsize):
                            try:
                                chunks.get_nowait()
                            except Empty:
                                break
                    try:
                        timestamp, data = chunks.get(timeout=0.15)
                    except Empty:
                        if time.monotonic() - last_audio > 4:
                            report('error', '麦克风暂未提供音频。请检查设备后重新开启音频感知。')
                            return
                        continue
                    last_audio = timestamp
                    if stop.is_set():
                        break
                    block = np.frombuffer(data, dtype=np.float32).reshape(-1, channels)
                    mono = block[:, 0] if channels == 1 else block.mean(axis=1)
                    samples = np.concatenate((samples, mono))
                    if personal_sigh is not None and personal_sigh.templates:
                        from .personal_sigh import SAMPLE_RATE, WINDOW_SAMPLES
                        personal_block = mono if rate == SAMPLE_RATE else np.interp(
                            np.arange(round(len(mono) * SAMPLE_RATE / rate)) * rate / SAMPLE_RATE,
                            np.arange(len(mono)), mono).astype(np.float32)
                        personal_samples = np.concatenate((personal_samples, personal_block))[-WINDOW_SAMPLES:]
                    if samples.size>round(rate*1.5):
                        samples=samples[-round(rate*1.5):];gate.interrupt()
                    if samples.size < window_frames:
                        continue
                    window = samples[:window_frames]
                    samples = samples[hop_frames:]
                    now=time.monotonic()
                    if now-last_probe>=0.25:
                        last_probe=now
                        try:peak=probe()
                        except (OSError,RuntimeError,ValueError):peak=None
                        if peak is not None and peak>=0.08:last_playback=now
                    playback_active=now-last_playback<=1.
                    if playback_active!=playback_state:
                        playback_state=playback_active;report('playback',playback_active)
                    acoustic=acoustic_sigh_profile(window,rate,noise_floor)
                    if acoustic.rms<max(.03,noise_floor*2.) and acoustic.crest_factor<6.:
                        noise_floor=.98*noise_floor+.02*max(.001,acoustic.rms)
                    scores=model.scores(window,rate) if acoustic.breath_like else {}
                    candidate=gate.observe(scores,timestamp,acoustic=acoustic,
                        playback_active=playback_active,sensitivity=sensitivity)
                    if candidate is not None:
                        last_personal=now
                    if (candidate is None and personal_sigh is not None and personal_sigh.templates
                            and len(personal_samples) == WINDOW_SAMPLES
                            and not playback_active and now-last_personal >= 15
                            and personal_sigh.match(personal_samples)):
                        last_personal=now
                        candidate=SighCandidate(now,1.)
                    if candidate and not stop.is_set() and not interrupted.is_set():
                        report('candidate', candidate)
        except (sounddevice.PortAudioError, OSError, RuntimeError, ValueError):
            report('error', '本地音频感知已停止。请检查麦克风权限和设备后重试。')
    except (sounddevice.PortAudioError, OSError, RuntimeError, ValueError):
        report('error', '找不到可用麦克风。请检查设备和 Windows 麦克风权限。')
    finally:
        meter.close()
        model.close()


class AudioSensing(QObject):
    """Coordinate an opt-in listening session from the GUI thread."""
    candidate = Signal(object)
    status_changed = Signal(str)
    _worker_message = Signal(int, str, object)
    MAX_CANDIDATE_AGE_SECONDS = 2.0

    def __init__(self, parent=None, *, listener=None, playback_probe=None,
                 sensitivity='balanced', personal_sigh=None):
        super().__init__(parent)
        self.status = '音频感知已关闭'
        self.sensitivity=sensitivity if sensitivity in {'conservative','balanced','sensitive'} else 'balanced'
        self.playback_probe=playback_probe
        self.personal_sigh=personal_sigh
        self._listener = listener or (lambda stop,report:_listen(stop,report,
            sensitivity=self.sensitivity,playback_probe=self.playback_probe,
            personal_sigh=self.personal_sigh))
        self._wanted = False
        self._closed = False
        self._failed = False
        self._serial = 0
        self._thread = None
        self._stop = None
        self._playback_active=False
        self._worker_message.connect(self._handle_message, Qt.ConnectionType.QueuedConnection)

    def update(self, *, enabled, studying, inhibited=False):
        """Call after consent, activity, playback or dictation state changes."""
        if self._closed:
            return
        wanted = bool(enabled and studying and not inhibited)
        if wanted != self._wanted:
            self._failed = False
        self._wanted = wanted
        if not self._wanted:
            if self._stop is not None:
                self._stop.set()
            if not enabled:
                self._set_status('音频感知已关闭')
            elif inhibited:
                self._set_status('语音输入或播报期间暂停感知')
            else:
                self._set_status('开始学习后启用本地音频感知')
        elif self._thread is None and not self._failed:
            self._start()

    def _set_status(self, value):
        if self.status != value:
            self.status = value
            self.status_changed.emit(value)

    def set_sensitivity(self,value):
        if value not in {'conservative','balanced','sensitive'} or value==self.sensitivity:return
        self.sensitivity=value
        if self._stop is not None:self._stop.set()

    def _start(self):
        self._serial += 1
        serial = self._serial
        stop = self._stop = Event()
        self._set_status('正在启动本地音频感知…')

        def report(kind, data=None):
            if not stop.is_set() or kind == 'finished':
                try:
                    self._worker_message.emit(serial, kind, data)
                except RuntimeError:
                    pass  # The GUI was destroyed during application shutdown.

        def run():
            try:
                self._listener(stop, report)
            except Exception:
                report('error', '音频感知遇到问题。请重新开启该功能。')
            finally:
                report('finished')

        self._thread = Thread(target=run, name='momo-audio-sensing', daemon=True)
        self._thread.start()

    @Slot(int, str, object)
    def _handle_message(self, serial, kind, data):
        if self._closed or serial != self._serial or self._stop is None:
            return
        if kind == 'finished':
            stopped = self._stop.is_set()
            self._stop = self._thread = None
            if self._wanted and not self._failed:
                if stopped:
                    self._start()
                else:
                    self._failed = True
                    self._set_status('音频感知已停止。请重新开启该功能。')
            return
        if self._stop.is_set() or not self._wanted:
            return
        if kind == 'listening':
            self._set_status(self._listening_status())
        elif kind=='playback':
            self._playback_active=bool(data);self._set_status(self._listening_status())
        elif kind == 'error':
            self._failed = True
            self._set_status(data)
        elif kind == 'candidate' and 0 <= time.monotonic() - data.timestamp <= self.MAX_CANDIDATE_AGE_SECONDS:
            self._set_status(self._listening_status()+' · 最近记录到叹气候选')
            self.candidate.emit(data)

    def _listening_status(self):
        label={'conservative':'保守','balanced':'均衡','sensitive':'灵敏'}[self.sensitivity]
        personal = (f' · 个人样本 {len(self.personal_sigh.templates)} 段'
                    if self.personal_sigh is not None and self.personal_sigh.templates else '')
        return ('本地音频感知中 · 灵敏度：'+label+personal
                +(' · 检测到电脑外放，已提高门槛' if self._playback_active else ''))

    def shutdown(self):
        self._closed = True
        self._wanted = False
        if self._stop is not None:
            self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
