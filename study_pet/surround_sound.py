"""CPU inference for the locally converted Surround Sound sigh detector."""
from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL_PATH = Path(__file__).resolve().parents[1] / 'assets/models/surround-sigh.onnx'
SAMPLE_RATE = 16000
FRAME_SAMPLES = 640
EMBEDDING_DIM = 256
TRAINING_WINDOW = 8 * SAMPLE_RATE
# Torchaudio uses a periodic Hann window, centered in its 512-point FFT.
FFT_WINDOW = np.pad(np.hanning(401)[:-1].astype(np.float32), (56, 56))


@lru_cache(maxsize=16)
def _lowpass_kernel(src_rate, dst_rate, taps=65):
    cutoff = 0.45 * dst_rate / src_rate
    indices = np.arange(taps, dtype=np.float64) - (taps - 1) / 2.0
    kernel = np.sinc(2.0 * cutoff * indices) * np.blackman(taps)
    kernel /= kernel.sum()
    return kernel.astype(np.float32)


def resample_audio(samples, src_rate, dst_rate=SAMPLE_RATE):
    """Band-limited resampling to prevent high-frequency aliasing on 44.1/48 kHz mics."""
    x = np.asarray(samples, dtype=np.float32).reshape(-1)
    if src_rate == dst_rate or x.size == 0:
        return x
    if x.size == 1:
        return x.copy()
    if src_rate > dst_rate:
        kernel = _lowpass_kernel(round(src_rate), round(dst_rate))
        pad = len(kernel) // 2
        mode = 'reflect' if x.size > pad else 'edge'
        x = np.convolve(np.pad(x, (pad, pad), mode=mode), kernel, mode='valid').astype(np.float32)
    out_len = max(1, round(x.size * dst_rate / src_rate))
    positions = np.arange(out_len, dtype=np.float64) * (src_rate / dst_rate)
    return np.interp(positions, np.arange(x.size, dtype=np.float64), x).astype(np.float32)


def power_spectrum(samples):
    padded = np.pad(samples, (256, 256), mode='reflect')
    frames = np.lib.stride_tricks.sliding_window_view(padded, 512)[::160]
    spectrum = np.abs(np.fft.rfft(frames * FFT_WINDOW, axis=1)) ** 2
    return np.ascontiguousarray(spectrum.T[None], dtype=np.float32)


def pool_embedding(samples_16k, frame_embeddings):
    """Aggregate 40 ms encoder embeddings over active audio frames into one unit vector."""
    if frame_embeddings is None or len(frame_embeddings) == 0:
        return None
    x = np.asarray(samples_16k, dtype=np.float32).reshape(-1)
    n_frames = min(len(frame_embeddings), x.size // FRAME_SAMPLES)
    if n_frames <= 0:
        return None
    framed = x[:n_frames * FRAME_SAMPLES].reshape(n_frames, FRAME_SAMPLES)
    energy = np.mean(framed * framed, axis=1)
    peak = float(energy.max())
    if peak <= 0.0:
        return None
    active = energy > max(peak * 0.12, 1e-8)
    if not active.any():
        return None
    weights = np.sqrt(energy[active]).astype(np.float32)
    vec = np.average(frame_embeddings[:n_frames][active], axis=0, weights=weights)
    if not np.isfinite(vec).all():
        return None
    norm = float(np.linalg.norm(vec))
    return (vec / norm).astype(np.float32) if norm > 0.0 else None


class SurroundSound:
    window_seconds = 2.0
    hop_seconds = 0.5

    def __init__(self, model_path=MODEL_PATH):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(model_path), options, providers=['CPUExecutionProvider'])
        self.has_embedding = 'embedding' in {output.name for output in self.session.get_outputs()}
        metadata = self.session.get_modelmeta().custom_metadata_map
        balanced = float(metadata['sigh_balanced'])
        self.thresholds = {
            'sensitive': float(metadata['sigh_sensitive']),
            'balanced': balanced,
            'conservative': max(.65, (1 + balanced) / 2),
        }

    def analyze(self, samples, rate):
        """Return (sigh_frame_scores, frame_embeddings_or_None, resampled_16k_clip)."""
        resampled = resample_audio(samples, rate, SAMPLE_RATE)
        count = min(resampled.size, TRAINING_WINDOW)
        if not count:
            empty_emb = np.empty((0, EMBEDDING_DIM), dtype=np.float32) if self.has_embedding else None
            return np.empty(0, dtype=np.float32), empty_emb, np.empty(0, dtype=np.float32)
        # Match upstream inference for short clips, discarding predictions on padding.
        clip = resampled[-count:]
        padded = np.pad(clip, (0, TRAINING_WINDOW - count))
        spectrum = power_spectrum(padded)
        n_frames = count // FRAME_SAMPLES + 1
        if self.has_embedding:
            frames, embeddings = self.session.run(['sigh', 'embedding'], {'power': spectrum})
            return frames[:n_frames], embeddings[:n_frames], clip
        frames = self.session.run(['sigh'], {'power': spectrum})[0]
        return frames[:n_frames], None, clip

    def scores(self, samples, rate):
        return self.analyze(samples, rate)[0]

    def close(self):
        self.session = None


def event_score(frames, threshold):
    """Require 160 ms of contiguous evidence, including a high-confidence frame."""
    if len(frames) < 4:
        return None
    smoothed = np.median(np.lib.stride_tricks.sliding_window_view(
        np.pad(frames, (2, 2), mode='edge'), 5), axis=1)
    runs = np.lib.stride_tricks.sliding_window_view(smoothed, 4)
    peaks = runs.max(axis=1)
    valid = (peaks > threshold) & (runs.min(axis=1) > .6 * threshold)
    return float(peaks[valid].max()) if valid.any() else None
