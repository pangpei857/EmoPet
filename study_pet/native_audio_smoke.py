"""Exercise the native microphone and both inference runtimes in one frozen process."""
import json
from pathlib import Path
import time

from PySide6.QtTest import QTest
import wave

import numpy as np

from .sensevoice_asr import SenseVoiceEngine
from .surround_sound import SurroundSound, resample_audio


def run(companion, preview, speech_sample):
    import sounddevice

    companion.show_chat()
    panel = companion.chat_panel
    speech = panel.speech
    panel.dictate_button.click()
    downloaded = speech.state == 'downloading'
    if downloaded:
        deadline = time.monotonic() + 600
        while speech.busy and time.monotonic() < deadline:
            QTest.qWait(100)
        assert speech._engine.ready(), panel.status.text()
        panel.dictate_button.click()
    assert speech.state == 'listening', panel.status.text()
    try:
        QTest.qWait(2100)
        rate = speech._asr_rate
        microphone = np.concatenate(speech._asr_chunks)
        panel.dictate_button.click()
        deadline = time.monotonic() + 25
        while speech.busy and time.monotonic() < deadline:
            QTest.qWait(50)
        assert speech.state == 'idle', panel.status.text()
    finally:
        speech.cancel()
    assert len(microphone) >= rate, 'Microphone returned less than one second'
    sigh = SurroundSound()
    frames, embeddings, _ = sigh.analyze(microphone, rate)
    assert np.isfinite(frames).all() and embeddings.shape == (len(frames), 256)
    if speech_sample:
        with wave.open(str(speech_sample), 'rb') as wav:
            assert wav.getsampwidth() == 2 and wav.getnchannels() == 1
            audio = np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2') / 32768.
            audio = resample_audio(audio, wav.getframerate())
    else:
        audio = resample_audio(microphone, rate)
    transcript = SenseVoiceEngine().transcribe(audio)
    if speech_sample:
        assert transcript, 'Speech fixture produced no text'
    assert np.isfinite(sigh.scores(microphone, rate)).all()
    if preview:
        Path(preview).with_suffix('.json').write_text(json.dumps({
            'downloaded_on_first_click': downloaded,
            'microphone_samples': len(microphone), 'rate': rate,
            'sigh_frames': len(frames), 'embedding_dim': embeddings.shape[1],
            'speech_fixture_transcript': transcript if speech_sample else None,
            'portaudio': str(sounddevice._libname),
        }, ensure_ascii=False, indent=2), encoding='utf-8')
