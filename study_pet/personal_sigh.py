"""Local sound templates for recognizing a user's own sighs."""

import json
import os
from pathlib import Path
from threading import Lock
import wave

import numpy as np

from .surround_sound import (
    EMBEDDING_DIM,
    MODEL_PATH as SURROUND_MODEL_PATH,
    SAMPLE_RATE,
    SurroundSound,
    pool_embedding,
    resample_audio,
)


WINDOW_SAMPLES = SAMPLE_RATE * 2
FEATURE_BINS = 32
STORAGE_VERSION = 2
EMBEDDING_KIND = 'surround_embedding_256'
EMBEDDING_THRESHOLDS = {
    'sensitive': 0.78,
    'balanced': 0.82,
    'conservative': 0.86,
}
DEFAULT_EMBEDDING_THRESHOLD = EMBEDDING_THRESHOLDS['balanced']
SPECTRUM_THRESHOLD = 0.94

_SHARED_LOCK = Lock()
_SHARED_MODEL = None
_SHARED_MODEL_PATH = None


def _shared_surround_model(model_path=SURROUND_MODEL_PATH):
    global _SHARED_MODEL, _SHARED_MODEL_PATH
    with _SHARED_LOCK:
        if not Path(model_path).is_file():
            return None
        if _SHARED_MODEL is None or _SHARED_MODEL_PATH != Path(model_path):
            _SHARED_MODEL = SurroundSound(model_path)
            _SHARED_MODEL_PATH = Path(model_path)
        return _SHARED_MODEL if _SHARED_MODEL.has_embedding else None


def read_wav(path):
    try:
        with wave.open(str(path), 'rb') as audio:
            rate = audio.getframerate()
            channels = audio.getnchannels()
            if (rate not in (SAMPLE_RATE, 44100, 48000) or channels not in (1, 2)
                    or audio.getsampwidth() != 2 or audio.getcomptype() != 'NONE'):
                raise ValueError('请导入 16 / 44.1 / 48 kHz、16 位 PCM WAV。')
            raw = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2')
    except (wave.Error, EOFError) as error:
        raise ValueError('无法读取 WAV 音频。') from error
    samples = raw.astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != SAMPLE_RATE:
        samples = resample_audio(samples, rate, SAMPLE_RATE)
    if not WINDOW_SAMPLES // 2 <= len(samples) <= SAMPLE_RATE * 10:
        raise ValueError('叹气样本需要持续 1～10 秒。')
    return samples


def has_active_sound(samples):
    """Reject silence, stationary room noise, and sub-200 ms clicks."""
    samples = np.asarray(samples, dtype=np.float32).reshape(-1)
    if len(samples) < SAMPLE_RATE or not np.isfinite(samples).all():
        return False
    frames = np.lib.stride_tricks.sliding_window_view(samples, 400)[::160]
    levels = np.sqrt(np.mean(frames * frames, axis=1))
    peak = float(np.max(levels))
    if peak <= 0.0:
        return False
    if float(np.sqrt(np.mean(samples * samples))) < 0.006:
        # A quiet exhale can stand out from the room even when its absolute gain is low.
        quiet, loud = np.percentile(levels, [15, 90])
        if loud < max(0.0008, 3.0 * quiet):
            return False
    active = (levels * levels) > max(peak * peak * 0.08, 1e-8)
    return int(active.sum()) >= 20


def sound_feature(samples):
    """Fallback spectral shape feature used only when Surround Sound ONNX is absent."""
    samples = np.asarray(samples, dtype=np.float32).reshape(-1)
    if not has_active_sound(samples):
        return None
    frames = np.lib.stride_tricks.sliding_window_view(samples, 512)[::160]
    spectrum = np.abs(np.fft.rfft(frames * np.hanning(512), axis=1)) ** 2
    frequencies = np.fft.rfftfreq(512, 1.0 / SAMPLE_RATE)
    # Build distinct FFT bin ranges to avoid repeating low-frequency bins.
    edges = np.unique(np.clip(
        np.searchsorted(frequencies, np.geomspace(80, 7600, FEATURE_BINS + 1)),
        2, spectrum.shape[1] - 1,
    ))
    band_energies = []
    for start, end in zip(edges[:-1], edges[1:]):
        band_energies.append(spectrum[:, start:max(start + 1, end)].mean(axis=1))
    if not band_energies:
        return None
    energies = np.stack(band_energies, axis=1)
    energy = energies.sum(axis=1)
    if np.max(energy) <= 0:
        return None
    active = energy > max(np.max(energy) * 0.08, 1e-8)
    if active.sum() < 20:
        return None
    log_bands = np.log(energies[active] + 1e-7)
    log_bands -= log_bands.mean(axis=1, keepdims=True)
    parts = np.array_split(log_bands, 3)
    feature = np.concatenate([part.mean(axis=0) for part in parts])
    feature -= feature.mean()
    norm = np.linalg.norm(feature)
    return (feature / norm).astype(np.float32) if norm > 0 else None


def similarity(left, right):
    return float(np.dot(left, right))


class PersonalSigh:
    def __init__(self, path, *, model=None, model_path=SURROUND_MODEL_PATH):
        self.path = Path(path)
        self._model = model
        self._model_path = Path(model_path)
        self.use_embedding = self._resolve_use_embedding()
        self.templates = []
        self.legacy_ignored = False
        self._load()

    def _resolve_use_embedding(self):
        if self._model is not None:
            return bool(getattr(self._model, 'has_embedding', False))
        return self._model_path.is_file()

    def _get_model(self):
        if self._model is not None:
            return self._model if getattr(self._model, 'has_embedding', False) else None
        return _shared_surround_model(self._model_path)

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError, TypeError):
            return
        if not isinstance(data, dict):
            return
        if self.use_embedding:
            if data.get('version') == STORAGE_VERSION and data.get('kind') == EMBEDDING_KIND:
                for row in data.get('templates', [])[:8]:
                    feature = np.asarray(row, dtype=np.float32)
                    if feature.shape == (EMBEDDING_DIM,) and np.isfinite(feature).all():
                        norm = float(np.linalg.norm(feature))
                        if norm > 0.0:
                            self.templates.append(feature / norm)
            elif data.get('templates'):
                self.legacy_ignored = True
            return
        if data.get('version') == 1:
            for row in data.get('templates', [])[:8]:
                feature = np.asarray(row, dtype=np.float32)
                if feature.ndim == 1 and feature.size > 0 and np.isfinite(feature).all():
                    norm = float(np.linalg.norm(feature))
                    if norm > 0.0:
                        self.templates.append(feature / norm)

    def _extract_feature(self, samples, *, frame_embeddings=None):
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if not has_active_sound(samples):
            return None
        if self.use_embedding:
            if frame_embeddings is not None:
                return pool_embedding(samples, frame_embeddings)
            model = self._get_model()
            if model is None:
                return None
            with _SHARED_LOCK:
                _, embeddings, clip = model.analyze(samples, SAMPLE_RATE)
            return pool_embedding(clip, embeddings)
        return sound_feature(samples)

    def threshold_for(self, sensitivity='balanced'):
        if self.use_embedding:
            return EMBEDDING_THRESHOLDS.get(sensitivity, DEFAULT_EMBEDDING_THRESHOLD)
        return SPECTRUM_THRESHOLD

    def add_wav(self, path):
        self.add_samples(read_wav(path))

    def extract_sample_feature(self, samples):
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        active_windows = []
        for start in range(0, max(1, len(samples) - WINDOW_SAMPLES + 1), SAMPLE_RATE // 4):
            window = samples[start:start + WINDOW_SAMPLES]
            if has_active_sound(window):
                active_windows.append((float(np.sqrt(np.mean(window * window))), window))
        if not active_windows:
            if not samples.size or float(np.max(np.abs(samples))) < 0.0001:
                raise ValueError('几乎没有收到麦克风信号，请检查静音、输入音量或更换输入设备。')
            raise ValueError('收到了声音，但没有提取到清晰的叹气。请先安静片刻，再自然叹气一次。')
        best_window = max(active_windows, key=lambda row: row[0])[1]
        selected = self._extract_feature(best_window)
        if selected is None:
            raise ValueError('收到了声音，但未能提取到有效叹气特征。请重试。')
        return selected

    def add_feature(self, feature):
        selected = np.asarray(feature, dtype=np.float32).reshape(-1)
        templates = (self.templates + [selected])[-8:]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        payload = (
            {'version': STORAGE_VERSION, 'kind': EMBEDDING_KIND,
             'templates': [item.tolist() for item in templates]}
            if self.use_embedding else
            {'version': 1, 'templates': [item.tolist() for item in templates]}
        )
        temporary.write_text(json.dumps(payload), encoding='utf-8')
        os.replace(temporary, self.path)
        self.templates = templates
        self.legacy_ignored = False

    def add_samples(self, samples):
        self.add_feature(self.extract_sample_feature(samples))

    def best_similarity(self, samples, *, frame_embeddings=None):
        templates = self.templates
        if not templates:
            return None
        feature = self._extract_feature(samples, frame_embeddings=frame_embeddings)
        if feature is None:
            return None
        return max(
            (similarity(feature, saved) for saved in templates if saved.shape == feature.shape),
            default=None,
        )

    def match(self, samples, threshold=None, *, frame_embeddings=None, sensitivity='balanced'):
        score = self.best_similarity(samples, frame_embeddings=frame_embeddings)
        limit = self.threshold_for(sensitivity) if threshold is None else threshold
        return score is not None and score >= limit

    def clear(self):
        self.path.unlink(missing_ok=True)
        self.templates = []
        self.legacy_ignored = False
