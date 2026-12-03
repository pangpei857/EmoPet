import tempfile
import unittest

from study_pet.long_term_memory import LongTermMemory


class LongTermMemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.memory=LongTermMemory(self.temp.name)

    def tearDown(self):self.temp.cleanup()

    def test_dedup_and_resolved_remains_resolved(self):
        first=self.memory.remember('open_question','傅里叶变换怎么理解',source_ids=['a'])
        self.memory.set_status(first,'resolved')
        second=self.memory.remember('open_question','傅里叶变换怎么理解',source='ai_summary',source_ids=['b'])
        self.assertEqual(first,second)
        self.assertEqual(self.memory.item(first)['status'],'resolved')
        self.assertEqual(self.memory.item(first)['source_ids'],['a','b'])

    def test_chinese_search_and_short_fallback(self):
        self.memory.remember('learning_point','傅里叶变换分解频率')
        self.assertTrue(self.memory.search('傅里叶变换'))
        self.assertTrue(self.memory.search('频率'))

    def test_consolidate_and_recall(self):
        facts={'scope':'session','target':'s1','tasks':[{'task':'线性代数'}],
               'notes':[{'text':'矩阵乘法还没搞懂'}],
               'chats':[{'id':'c1','status':'complete','question':'矩阵乘法为什么这样算'}],
               'study_seconds':600,'behaviors':{}}
        ai={'open_questions':[{'text':'矩阵乘法的几何意义','turn_ids':['c1']}],
            'learning_points':[{'text':'矩阵乘法表示线性映射','turn_ids':['c1']}]}
        self.assertGreaterEqual(self.memory.consolidate_session(facts,ai),4)
        self.assertTrue(self.memory.recall_for_task('矩阵乘法'))
        self.assertLessEqual(len(self.memory.prompt_context('矩阵乘法','线性代数')),800)

    def test_disabled_edit_delete_and_clear(self):
        item=self.memory.remember('preference','喜欢短提示')
        self.memory.set_enabled(False)
        self.assertIsNone(self.memory.remember('note','今天学会了'))
        todo=self.memory.remember('todo','复习线性代数')
        self.assertTrue(todo)
        self.assertTrue(self.memory.edit(item,'喜欢分步提示'))
        self.assertTrue(self.memory.forget(item))
        self.memory.clear();self.assertIsNotNone(self.memory.item(todo))
        self.memory.clear(keep_todos=False);self.assertIsNone(self.memory.item(todo))

    def test_reflect_resolves_matching_question(self):
        item=self.memory.remember('open_question','矩阵乘法怎么计算',topic='线性代数')
        self.memory.reflect('线性代数',['矩阵乘法怎么计算，我已经搞懂了'])
        self.assertEqual(self.memory.item(item)['status'],'resolved')
