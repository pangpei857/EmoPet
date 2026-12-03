import tempfile
import unittest
from pathlib import Path
from datetime import datetime

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from study_pet.chat_core import build_messages,parse_actions,validate_action
from study_pet.chat_ui import ChatPanel
from study_pet.memory_ui import MemoryPanel
from study_pet.long_term_memory import LongTermMemory
from study_pet.storage import Store
from study_pet.ui import Companion
from study_pet.history import LOCAL_ZONE

APP=QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)


class ChatActionTests(unittest.TestCase):
    def test_parse_and_validate(self):
        clean,actions=parse_actions('试试下一步。\n<<ACTION {"type":"add_todo","title":"复习矩阵"}>>')
        self.assertEqual(clean,'试试下一步。')
        self.assertEqual(actions,[{'type':'add_todo','title':'复习矩阵'}])
        self.assertEqual(parse_actions('回答\n<<ACTION {"type":')[0],'回答')
        self.assertIsNone(validate_action({'type':'start_focus','title':'复习','minutes':True}))
        self.assertIsNone(validate_action({'type':'unknown'}))

    def test_messages_include_only_explicit_memory_and_strip_cards(self):
        turns=[{'status':'complete','user_text':'你好','answer':'回答\n<<ACTION {"type":"add_todo","title":"复习矩阵"}>>'}]
        messages=build_messages(turns,'继续',long_memory='已确认的学习事实')
        self.assertIn('已确认的学习事实',messages[0]['content'])
        self.assertNotIn('ACTION',messages[2]['content'])
        self.assertNotIn('已确认的学习事实',build_messages([], '继续')[0]['content'])

    def test_panel_cards_and_memory_checkbox(self):
        with tempfile.TemporaryDirectory() as directory:
            panel=ChatPanel(Store(Path(directory)),long_memory_context=lambda q,t:'复习矩阵')
            panel.update_long_memory_choice();self.assertTrue(panel.long_memory_check.isEnabled())
            panel.long_memory_check.setChecked(True)
            panel.long_memory_context=lambda q,t:'新内容'
            panel.update_long_memory_choice();self.assertTrue(panel.long_memory_check.isChecked())
            panel._turns=[{'id':'turn-1','status':'complete','purpose':'chat','user_text':'你好',
                'answer':'好的\n<<ACTION {"type":"add_todo","title":"复习矩阵"}>>'}]
            requested=[];panel.action_requested.connect(requested.append)
            panel.render();self.assertEqual(panel.action_layout.count(),1)
            button=panel.action_layout.itemAt(0).widget();button.click()
            self.assertEqual(len(requested),1);self.assertFalse(button.isEnabled())
            panel.shutdown();panel.deleteLater()

    def test_memory_panel_basic_operations(self):
        with tempfile.TemporaryDirectory() as directory:
            memory=LongTermMemory(directory);panel=MemoryPanel(memory)
            panel.new_preference.setText('喜欢短提示');panel.add_preference()
            self.assertEqual(panel.table.rowCount(),1)
            panel.table.selectRow(0);panel.resolve_selected()
            self.assertEqual(memory.items()[0]['status'],'resolved')
            panel.reopen_selected();self.assertEqual(memory.items()[0]['status'],'active')
            panel.delete_selected();self.assertEqual(memory.items(),[])
            panel.deleteLater()

    def test_companion_executes_only_valid_clicked_actions(self):
        with tempfile.TemporaryDirectory() as directory:
            companion=Companion(Store(Path(directory)),tray_enabled=False,music_autostart=False)
            try:
                companion.timer.stop();companion.history.clock=lambda:datetime(2026,12,3,10,tzinfo=LOCAL_ZONE)
                self.assertIn('无效',companion.execute_chat_action({'type':'danger'}))
                self.assertIn('已加入',companion.execute_chat_action({'type':'add_todo','title':'复习矩阵'}))
                self.assertEqual(len(companion.long_memory.items('todo')),1)
                self.assertIn('已记下',companion.execute_chat_action(
                    {'type':'remember','kind':'preference','content':'喜欢分步解释'}))
                self.assertIn('2026-12-03',companion.execute_chat_action({'type':'query_history','day':'today'}))
                self.assertIn('已开始',companion.execute_chat_action(
                    {'type':'start_focus','title':'复习矩阵','minutes':5}))
                self.assertIn('请先完成',companion.execute_chat_action(
                    {'type':'start_focus','title':'继续学习','minutes':5}))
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

    def test_begin_recalls_open_question(self):
        with tempfile.TemporaryDirectory() as directory:
            companion=Companion(Store(Path(directory)),tray_enabled=False,music_autostart=False)
            try:
                companion.timer.stop();companion.panel.task.setText('矩阵乘法')
                companion.long_memory.remember('open_question','矩阵乘法的几何意义',topic='矩阵乘法')
                companion.begin()
                self.assertIn('上次这块还留着',companion.pet.bubble.raw_text)
            finally:
                companion.timer.stop()
                APP.aboutToQuit.disconnect(companion.shutdown_audio)
                APP.aboutToQuit.disconnect(companion.summary_service.shutdown)
                companion.shutdown_vision();companion.shutdown_chat();companion.shutdown_audio()
                companion.shutdown_music();companion.summary_service.shutdown()
                for timer in (companion.pet.canvas._animation,companion.pet.canvas._click_timer,
                    companion.pet._bubble_timer,companion.pet._mood_timer,companion.pet._screen_timer):timer.stop()
                for widget in (companion.panel,companion.pet):widget.hide();widget.deleteLater()
                APP.sendPostedEvents(None,QEvent.Type.DeferredDelete);APP.processEvents()
