import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from PySide6.QtCore import QEvent
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtWidgets import QApplication,QMessageBox

from study_pet.chat_ui import ChatComposer,ChatPanel
from study_pet.perception import Box,Observation,VisionSettings
from study_pet.storage import Store
from study_pet.vision_behavior import BehaviorTracker
from study_pet.ui import Companion

APP=QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)


class ComposerImeTests(unittest.TestCase):
    def test_placeholder_disappears_during_preedit_and_returns_after_cancel(self):
        composer=ChatComposer('输入提示')
        composer.inputMethodEvent(QInputMethodEvent('ni',[]))
        self.assertEqual(composer.placeholderText(),'')
        composer.inputMethodEvent(QInputMethodEvent('',[]))
        self.assertEqual(composer.placeholderText(),'输入提示')
        composer.deleteLater()


class IdlePresenceTests(unittest.TestCase):
    def test_idle_camera_tracks_presence_without_recording_study_interval(self):
        tracker=BehaviorTracker(VisionSettings(presence_seconds=5))
        face=Box(.3,.2,.5,.5);person=Box(.2,.1,.7,.9)
        for i in range(4):
            events=tracker.update(Observation(i*.25,faces=(face,),persons=(person,),
                person_fresh=True,face_state='single',primary_face=0,primary_id=1),active=False)
            self.assertEqual(events,[])
        self.assertEqual(tracker.state,'present')
        for i in range(1,25):
            tracker.update(Observation(1+i*.25,person_fresh=True,face_state='absent'),active=False)
        self.assertEqual(tracker.state,'away')
        self.assertEqual(tracker.segments,{})


class AutomaticMemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.store=Store(Path(self.temp.name))
        self.memory='上次讨论过矩阵乘法'
        self.panel=ChatPanel(self.store,long_memory_context=lambda q,t:self.memory)

    def tearDown(self):
        self.panel.shutdown();self.panel.deleteLater()
        APP.sendPostedEvents(None,QEvent.Type.DeferredDelete);APP.processEvents();self.temp.cleanup()

    def test_explicit_once_consent_persists_and_new_chat_uses_memory(self):
        self.panel.memory_auto_check.setChecked(False)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            self.panel.memory_auto_check.setChecked(True)
        self.assertTrue(self.store.get('chat_memory_auto'))
        self.panel.new_conversation();self.panel.composer.setPlainText('矩阵乘法怎么理解')
        self.assertTrue(self.panel.long_memory_check.isChecked())
        self.memory='上次讨论过线性映射';self.panel.update_long_memory_choice()
        self.assertTrue(self.panel.long_memory_check.isChecked())
        self.panel.long_memory_check.click()
        self.assertFalse(self.panel.long_memory_check.isChecked())
        self.panel.composer.setPlainText('换个问题')
        self.assertFalse(self.panel.long_memory_check.isChecked())
        self.panel.new_conversation();self.panel.composer.setPlainText('新的对话')
        self.assertTrue(self.panel.long_memory_check.isChecked())

    def test_consent_rejection_keeps_memory_manual(self):
        self.panel.memory_auto_check.setChecked(False)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):
            self.panel.memory_auto_check.setChecked(True)
        self.assertFalse(self.panel.memory_auto_check.isChecked())
        self.assertFalse(self.store.get('chat_memory_auto',False))

    def test_new_install_defaults_to_all_four_checked_when_memory_exists(self):
        self.panel.memory_context=lambda:'喜欢简短的提示'
        self.panel.update_context_label()
        self.assertTrue(self.panel.context_check.isChecked())
        self.assertTrue(self.panel.memory_check.isChecked())
        self.assertTrue(self.panel.long_memory_check.isChecked())
        self.assertTrue(self.panel.memory_auto_check.isChecked())
        self.panel.new_conversation();self.panel.update_context_label()
        self.assertTrue(self.panel.memory_check.isChecked())
        self.assertTrue(self.panel.long_memory_check.isChecked())

    def test_saved_auto_memory_opt_out_is_respected(self):
        self.panel.shutdown();self.panel.deleteLater()
        self.store.save(chat_memory_auto=False)
        self.panel=ChatPanel(self.store,long_memory_context=lambda q,t:self.memory)
        self.assertFalse(self.panel.memory_auto_check.isChecked())
        self.assertFalse(self.panel.long_memory_check.isChecked())


class CompanionCenterTests(unittest.TestCase):
    def test_chat_and_review_open_inside_center(self):
        with tempfile.TemporaryDirectory() as directory:
            companion=Companion(Store(Path(directory)),tray_enabled=False,music_autostart=False)
            try:
                companion.timer.stop()
                self.assertEqual([companion.panel.sections.tabText(i) for i in range(3)],
                                 ['专注', '聊天', '回顾'])
                companion.show_chat()
                self.assertEqual(companion.panel.sections.currentIndex(),1)
                self.assertIs(companion.chat_panel.parent(),companion.panel.chat_page)
                self.assertEqual(companion.chat_panel.tabs.tabText(0),'对话')
                companion.show_memory()
                self.assertEqual(companion.panel.sections.currentIndex(),2)
                self.assertGreaterEqual(companion.panel.review_tabs.indexOf(companion.memory_panel),0)
            finally:
                companion.timer.stop()
                APP.aboutToQuit.disconnect(companion.shutdown_audio)
                APP.aboutToQuit.disconnect(companion.summary_service.shutdown)
                companion.shutdown_vision();companion.shutdown_chat();companion.shutdown_audio()
                companion.shutdown_music();companion.summary_service.shutdown()
                for timer in (companion.pet.canvas._animation,companion.pet.canvas._click_timer,
                    companion.pet._bubble_timer,companion.pet._mood_timer,companion.pet._screen_timer):timer.stop()
                for widget in (companion.memory_panel,companion.chat_panel,companion.panel,companion.pet):
                    if widget:widget.hide();widget.deleteLater()
                APP.sendPostedEvents(None,QEvent.Type.DeferredDelete);APP.processEvents()
