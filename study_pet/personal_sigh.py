"""Local sound templates for recognizing a user's own sighs."""

import json
import os
from pathlib import Path
import wave

import numpy as np


SAMPLE_RATE = 16000
WINDOW_SAMPLES = SAMPLE_RATE * 2
FEATURE_BINS = 32


def read_wav(path):
    try:
        with wave.open(str(path), 'rb') as audio:
            if (audio.getframerate() != SAMPLE_RATE or audio.getnchannels() != 1
                    or audio.getsampwidth() != 2 or audio.getcomptype() != 'NONE'):
                raise ValueError('请导入 16 kHz、单声道、16 位 PCM WAV。')
            samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype='<i2')
    except (wave.Error, EOFError) as error:
        raise ValueError('无法读取 WAV 音频。') from error
    if not WINDOW_SAMPLES // 2 <= len(samples) <= SAMPLE_RATE * 10:
        raise ValueError('叹气样本需要持续 1～10 秒。')
    return samples.astype(np.float32) / 32768


def sound_feature(samples):
    """Summarize the frequency shape and its change across one short sound."""
    samples = np.asarray(samples, dtype=np.float32)
    if len(samples) < SAMPLE_RATE:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(samples, 400)[::160]
    spectrum = np.abs(np.fft.rfft(frames * np.hanning(400), axis=1)) ** 2
    frequencies = np.fft.rfftfreq(400, 1 / SAMPLE_RATE)
    bands = np.geomspace(40, 7600, FEATURE_BINS + 1)
    band_energies = []
    for low, high in zip(bands[:-1], bands[1:]):
        start = max(1, np.searchsorted(frequencies, low))
        end = max(start + 1, np.searchsorted(frequencies, high))
        band_energies.append(spectrum[:, start:end].mean(axis=1))
    energies = np.stack(band_energies, axis=1)
    energy = energies.sum(axis=1)
    if np.sqrt(np.mean(samples * samples)) < 0.006 or np.max(energy) <= 0:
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
    def __init__(self, path):
        self.path = Path(path)
        self.templates = []
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(data, dict) and data.get('version') == 1:
                for row in data.get('templates', [])[:8]:
                    feature = np.asarray(row, dtype=np.float32)
                    if feature.shape == (FEATURE_BINS * 3,) and np.isfinite(feature).all():
                        norm = np.linalg.norm(feature)
                        if norm > 0:
                            self.templates.append(feature / norm)
        except (OSError, ValueError, TypeError):
            pass

    def add_wav(self, path):
        self.add_samples(read_wav(path))

    def add_samples(self, samples):
        samples = np.asarray(samples, dtype=np.float32)
        candidates = []
        for start in range(0, max(1, len(samples) - WINDOW_SAMPLES + 1), SAMPLE_RATE // 4):
            window = samples[start:start + WINDOW_SAMPLES]
            feature = sound_feature(window)
            if feature is not None:
                candidates.append((float(np.sqrt(np.mean(window * window))), feature))
        if not candidates:
            raise ValueError('样本中的声音过轻或过短，请重新录制。')
        selected = max(candidates, key=lambda row: row[0])[1]
        templates = (self.templates + [selected])[-8:]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps({'version': 1, 'templates':
            [feature.tolist() for feature in templates]}), encoding='utf-8')
        os.replace(temporary, self.path)
        self.templates = templates

    def match(self, samples, threshold=0.94):
        feature = sound_feature(samples)
        return feature is not None and any(similarity(feature, saved) >= threshold
                                           for saved in self.templates)

    def clear(self):
        self.path.unlink(missing_ok=True)
        self.templates = []
