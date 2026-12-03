import unittest

from study_pet.care_reflection import CareContext, CareReflection
from study_pet.perception import FeedbackEvent
from study_pet.proactive import ProactiveCoach


class CareReflectionTests(unittest.TestCase):
    def setUp(self):
        self.reflection = CareReflection()
        self.care = FeedbackEvent('confused', '需要帮忙吗？', 'care', 'behavior-1')

    def test_recent_chat_defers_support_without_consuming_cooldown(self):
        now = 1000.0
        coach = ProactiveCoach(clock=lambda: now)
        context = CareContext(task='线性代数', focus_active=True,
                              last_chat_seconds=30, recent_user_text='这题不会')
        self.assertIsNone(coach.choose(self.care, review=lambda e: self.reflection.review(e, context)))
        context = CareContext(task='线性代数', focus_active=True,
                              last_chat_seconds=181, recent_user_text='这题不会')
        delivered = coach.choose(self.care, review=lambda e: self.reflection.review(e, context))
        self.assertEqual(delivered.behavior_id, 'behavior-1')
        self.assertIn('刚才提到的难点', delivered.text)

    def test_unknown_presence_and_break_handling(self):
        self.assertIsNone(self.reflection.review(self.care, CareContext(presence='unknown')))
        due = FeedbackEvent('break_due', '休息一下？', 'care')
        self.assertIs(self.reflection.review(due, CareContext(presence='unknown')), due)

    def test_task_aware_message_does_not_claim_to_see_content(self):
        event = self.reflection.review(self.care, CareContext(task='英语阅读', focus_active=True))
        self.assertIn('英语阅读', event.text)
        self.assertIn('如果', event.text)


if __name__ == '__main__':
    unittest.main()
