import base64
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from study_pet.chat_ui import ChatPanel
from study_pet.speech import LocalSpeech
from study_pet.storage import Store


APP = QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)


def wait_until(predicate):
    for _ in range(250):
        if predicate():
            return
        QTest.qWait(20)
    raise AssertionError("Timed out waiting for the local speech process")


def child(script):
    return sys.executable, ["-u", "-c", script]


class LocalSpeechTests(unittest.TestCase):
    def setUp(self):
        self.speech = LocalSpeech()
        self.addCleanup(self.speech.shutdown)

    def test_recognition_waits_for_stop_and_preserves_chinese(self):
        transcript = "请解释一下这道题。"
        encoded = base64.b64encode(transcript.encode("utf-8")).decode("ascii")
        script = f"import sys\nprint('READY')\nprint('PART {encoded}')\nsys.stdout.flush()\nsys.stdin.readline()"
        states, results, errors = [], [], []
        self.speech.state_changed.connect(states.append)
        self.speech.recognized.connect(results.append)
        self.speech.failed.connect(errors.append)
        with patch.object(self.speech, "_command", return_value=child(script)):
            self.assertTrue(self.speech.start_recognition())
            wait_until(lambda: self.speech.state == "listening")
            wait_until(lambda: len(self.speech._parts) == 1)
            self.assertFalse(self.speech.speak("cannot play while recording"))
            self.assertEqual(results, [])
            self.assertTrue(self.speech.stop_recognition())
            wait_until(lambda: not self.speech.busy)
        self.assertEqual(results, [transcript])
        self.assertEqual(errors, [])
        self.assertEqual(states, ["starting", "listening", "finishing", "idle"])

    def test_stop_waits_for_final_text_even_without_partial_transcript(self):
        encoded = base64.b64encode('最后一句'.encode()).decode()
        script = f"import sys\nprint('READY',flush=True)\nsys.stdin.read()\nprint('TEXT {encoded}',flush=True)"
        results = []
        self.speech.recognized.connect(results.append)
        with patch.object(self.speech, '_command', return_value=child(script)):
            self.speech.start_recognition()
            wait_until(lambda: self.speech.state == 'listening')
            self.speech.stop_recognition()
            wait_until(lambda: not self.speech.busy)
        self.assertEqual(results, ['最后一句'])

    def test_synthesis_receives_runtime_payload_over_stdin(self):
        text = '书名《红楼梦》，引号 " 和反斜杠 \\ 均为朗读文本。'
        script = ("import base64, sys\n"
                  f"assert base64.b64decode(sys.stdin.readline()).decode('utf-8')=={ascii(text)}\n"
                  "print('DONE')")
        errors = []
        self.speech.failed.connect(errors.append)
        with patch.object(self.speech, "_command", return_value=child(script)):
            self.assertTrue(self.speech.speak(text))
            wait_until(lambda: not self.speech.busy)
        self.assertEqual(errors, [])

    def test_missing_chinese_engine_returns_actionable_failure(self):
        errors = []
        self.speech.failed.connect(errors.append)
        with patch.object(self.speech, "_command", return_value=child("print('ERROR NO_CHINESE_RECOGNIZER')")):
            self.assertTrue(self.speech.start_recognition())
            wait_until(lambda: not self.speech.busy)
        self.assertEqual(len(errors), 1)
        self.assertIn("中文听写引擎", errors[0])


class SpeechAndMemoryChatTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="momo-speech-test-")
        self.addCleanup(self.directory.cleanup)
        self.store = Store(Path(self.directory.name))
        self.speech = LocalSpeech()
        self.addCleanup(self.speech.shutdown)
        self.memory = ""
        self.panel = ChatPanel(self.store, speech=self.speech, memory_context=lambda:self.memory)
        self.addCleanup(self.panel.close)
        self.panel.show()

    def test_recognition_only_adds_editable_draft_and_never_sends(self):
        self.panel.composer.setPlainText("我正在学习")
        encoded = base64.b64encode("线性代数。".encode()).decode("ascii")
        script = f"import sys\nprint('READY')\nprint('PART {encoded}')\nsys.stdout.flush()\nsys.stdin.readline()"
        with patch.object(self.speech, "_command", return_value=child(script)), \
                patch.object(self.panel.client, "start") as send:
            self.panel.dictate_button.click()
            wait_until(lambda: self.speech.state == "listening")
            wait_until(lambda: len(self.speech._parts) == 1)
            self.assertFalse(self.panel.send_button.isEnabled())
            self.panel.dictate_button.click()
            wait_until(lambda: not self.speech.busy)
            send.assert_not_called()
        self.assertEqual(self.panel.composer.toPlainText(), "我正在学习\n线性代数。")
        self.assertTrue(self.panel.send_button.isEnabled())
        self.assertEqual(self.panel.chats.conversations(), [])

    def test_closing_chat_releases_recognition_and_preserves_draft(self):
        self.panel.composer.setPlainText("已经输入的草稿")
        with patch.object(self.speech, "_command", return_value=child("import sys\nprint('READY')\nsys.stdin.readline()")):
            self.panel.dictate_button.click()
            wait_until(lambda: self.speech.state == "listening")
            self.panel.close()
            wait_until(lambda: not self.speech.busy)
        self.assertEqual(self.panel.composer.toPlainText(), "已经输入的草稿")

    def test_memory_share_requires_new_consent_if_preview_changed(self):
        self.assertTrue(self.panel.memory_check.isEnabled())
        self.assertTrue(self.panel.memory_check.isChecked())
        self.assertTrue(self.panel.long_memory_check.isChecked())
        self.memory = "偏好一"
        self.panel.update_context_label()
        self.assertIn(self.memory, self.panel.memory_check.toolTip())
        self.assertTrue(self.panel.memory_check.isEnabled())
        self.assertTrue(self.panel.memory_check.isChecked())
        self.panel.composer.setPlainText("继续学习")
        self.memory = "偏好二"
        with patch.object(self.panel.vault, "load", return_value="test-key"), \
                patch.object(self.panel.client, "start") as send:
            self.assertFalse(self.panel.send())
            send.assert_not_called()
            self.assertFalse(self.panel.memory_check.isChecked())
            self.panel.memory_check.setChecked(True)
            self.assertTrue(self.panel.send())
            messages = send.call_args.args[2]
            self.assertIn(self.memory, messages[0]["content"])
            self.assertTrue(self.panel.memory_check.isChecked())

    def test_default_memory_choices_allow_sending_when_no_memory_exists(self):
        self.panel.composer.setPlainText('你好')
        self.assertTrue(self.panel.memory_check.isChecked())
        self.assertTrue(self.panel.long_memory_check.isChecked())
        with patch.object(self.panel.vault, 'load', return_value='test-key'), \
                patch.object(self.panel.client, 'start') as send:
            self.assertTrue(self.panel.send())
            send.assert_called_once()


class SenseVoiceAsrTests(unittest.TestCase):
    def test_prepare_audio_resamples_trims_and_cleans_tags(self):
        import numpy as np
        from study_pet.sensevoice_asr import clean_transcript, prepare_audio_for_asr

        self.assertEqual(clean_transcript('<|zh|><|NEUTRAL|>明天下午3点开会。'), '明天下午3点开会。')
        # 48 kHz quiet sine wave with 1s leading/trailing silence -> resampled to 16 kHz & trimmed
        sr = 48000
        t = np.linspace(0, 1.0, sr, endpoint=False, dtype=np.float32)
        tone = 0.05 * np.sin(2 * np.pi * 440.0 * t).astype(np.float32)
        silence = np.zeros(sr, dtype=np.float32)
        audio, peak = prepare_audio_for_asr([silence, tone, silence], sr)
        self.assertAlmostEqual(peak, 0.05, delta=0.01)
        # 1s tone + 0.5s padding ~ 24000 samples (well below full 3s = 48000 samples)
        self.assertLess(audio.size, 32000)
        self.assertGreater(audio.size, 14000)
        # Quiet 0.05 peak gently lifted toward ~0.40 without clipping
        self.assertGreater(float(np.max(np.abs(audio))), 0.25)

        dead_audio, dead_peak = prepare_audio_for_asr([np.zeros(8000, dtype=np.float32)], 16000)
        self.assertLess(dead_peak, 0.002)

    def test_sensevoice_capture_flow_and_on_demand_download(self):
        import numpy as np
        with tempfile.TemporaryDirectory(prefix='momo-sv-test-') as tmpdir:
            speech = LocalSpeech(model_dir=Path(tmpdir))
            self.addCleanup(speech.shutdown)

            # 1. Missing model triggers on-demand download with progress & model_ready
            progress_events, ready_events = [], []
            speech.download_progress.connect(lambda p, m: progress_events.append((p, m)))
            speech.model_ready.connect(lambda: ready_events.append(True))

            def fake_download(target, *, progress_cb=None, cancel_event=None):
                if progress_cb:
                    progress_cb(50, 'half')
                    progress_cb(100, 'done')
                return target

            with patch('study_pet.speech._sensevoice_deps_available', return_value=True), \
                    patch('study_pet.speech.download_sensevoice_model', side_effect=fake_download):
                self.assertTrue(speech.start_recognition())
                wait_until(lambda: not speech.busy)
            self.assertTrue(ready_events)
            self.assertTrue(any(p == 100 for p, _ in progress_events))

            # 2. Ready model records via sounddevice and emits SenseVoice transcript
            results, states = [], []
            speech.recognized.connect(results.append)
            speech.state_changed.connect(states.append)

            class FakeStream:
                def stop(self):
                    pass

                def close(self):
                    pass

            def fake_open(sd, callback, preferred_name=''):
                # Feed 0.5s of audible signal immediately
                t = np.linspace(0, 0.5, 8000, endpoint=False, dtype=np.float32)
                sig = (0.3 * np.sin(2 * np.pi * 300.0 * t)).reshape(-1, 1)
                callback(sig, len(sig), None, None)
                return FakeStream(), 16000

            with patch('study_pet.speech._sensevoice_deps_available', return_value=True), \
                    patch.object(speech._engine, 'ready', return_value=True), \
                    patch.object(speech._engine, '_ensure_recognizer', return_value=object()), \
                    patch.object(speech._engine, 'transcribe', return_value='明天下午3点提醒我开组会。'), \
                    patch('study_pet.speech.open_input_stream', side_effect=fake_open):
                self.assertTrue(speech.start_recognition())
                wait_until(lambda: speech.state == 'listening')
                self.assertTrue(speech.stop_recognition())
                wait_until(lambda: not speech.busy)
            self.assertEqual(results, ['明天下午3点提醒我开组会。'])
            self.assertEqual(states, ['starting', 'listening', 'finishing', 'idle'])
