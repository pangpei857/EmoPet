"""Checks for local personal sigh calibration and stored features."""

from pathlib import Path
import tempfile
import unittest
import wave

import numpy as np

from study_pet.personal_sigh import PersonalSigh, SAMPLE_RATE, WINDOW_SAMPLES


class PersonalSighTests(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
