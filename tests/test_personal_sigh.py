"""Checks for local personal sigh calibration and stored features."""

import json
from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np

from study_pet.personal_sigh import (
    EMBEDDING_KIND,
    PersonalSigh,
    SAMPLE_RATE,
    STORAGE_VERSION,
    WINDOW_SAMPLES,
)
from study_pet.surround_sound import EMBEDDING_DIM


class PersonalSighTests(unittest.TestCase):
    def test_quiet_breath_stands_out_from_stationary_background(self):
        rng = np.random.default_rng(42)
        room = rng.normal(0, 0.00018, WINDOW_SAMPLES).astype(np.float32)
        exhale = room.copy()
        length = SAMPLE_RATE
        exhale[4000:4000+length] += rng.normal(0, 0.002, length) * np.hanning(length)
        with tempfile.TemporaryDirectory() as directory:
            personal = PersonalSigh(Path(directory) / 'features.json')
            with self.assertRaises(ValueError):
                personal.add_samples(room)
            personal.add_samples(exhale)
            self.assertTrue(personal.match(exhale))

    def test_import_persists_features_and_matches_new_windows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            seconds = np.arange(WINDOW_SAMPLES) / SAMPLE_RATE
            sample = (0.12 * np.sin(2 * np.pi * 240 * seconds)).astype(np.float32)
            with wave.open(str(path / 'sample.wav'), 'wb') as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(SAMPLE_RATE)
                audio.writeframes((sample * 32767).astype('<i2').tobytes())

            personal = PersonalSigh(path / 'features.json')
            personal.add_wav(path / 'sample.wav')
            self.assertTrue(PersonalSigh(path / 'features.json').match(sample * 0.7))
            self.assertNotIn('sample.wav', (path / 'features.json').read_text())
            self.assertFalse(personal.match(np.zeros(WINDOW_SAMPLES, dtype=np.float32)))
            personal.clear()
            self.assertFalse((path / 'features.json').exists())
            self.assertFalse(personal.match(sample))

    def test_embedding_storage_v2_and_legacy_v1_retirement(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Path(directory) / 'personal_sigh.json'
            store.write_text(json.dumps({'version': 1, 'templates': [[0.1] * 96]}), encoding='utf-8')
            personal = PersonalSigh(store)
            if personal.use_embedding:
                self.assertEqual(personal.templates, [])
                self.assertTrue(personal.legacy_ignored)
                seconds = np.arange(WINDOW_SAMPLES) / SAMPLE_RATE
                sample = (0.10 * np.sin(2 * np.pi * 320 * seconds)).astype(np.float32)
                personal.add_samples(sample)
                self.assertFalse(personal.legacy_ignored)
                self.assertEqual(personal.templates[0].shape, (EMBEDDING_DIM,))
                saved = json.loads(store.read_text(encoding='utf-8'))
                self.assertEqual(saved['version'], STORAGE_VERSION)
                self.assertEqual(saved['kind'], EMBEDDING_KIND)

    def test_read_wav_resamples_48k_stereo(self):
        with tempfile.TemporaryDirectory() as directory:
            wav_path = Path(directory) / 'stereo48k.wav'
            t = np.arange(48000 * 2) / 48000.0
            mono = (0.12 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)
            stereo = np.stack((mono, mono), axis=1)
            with wave.open(str(wav_path), 'wb') as audio:
                audio.setnchannels(2)
                audio.setsampwidth(2)
                audio.setframerate(48000)
                audio.writeframes((stereo * 32767).astype('<i2').tobytes())
            personal = PersonalSigh(Path(directory) / 'features.json')
            personal.add_wav(wav_path)
            self.assertEqual(len(personal.templates), 1)


if __name__ == '__main__':
    unittest.main()
