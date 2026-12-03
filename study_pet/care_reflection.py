"""Local, bounded reflection on a proactive care candidate.

This layer uses summaries already held by the app. It never captures images or
calls the chat provider. The existing coach and UI gates still own delivery.
"""
from dataclasses import dataclass

from .perception import FeedbackEvent


@dataclass(frozen=True)
class CareContext:
    task: str = ''
    focus_active: bool = False
    presence: str = 'unobserved'
    confused_level: int = 0
    distracted_level: int = 0
    last_chat_seconds: float | None = None
    recent_user_text: str = ''


class CareReflection:
    """Decide whether a fresh candidate should be said and phrase it briefly."""

    def review(self, event, context: CareContext):
        if event is None or event.kind == 'break_due':
            return event

        # A recent conversation already offered a chance to ask for help.
        if (event.kind in {'care', 'confused', 'sigh'}
                and context.last_chat_seconds is not None
                and 0 <= context.last_chat_seconds < 180):
            return None

        # Do not turn uncertain visual evidence into a claim about the student.
        if event.kind in {'confused', 'head_down'} and context.presence in {'away', 'unknown'}:
            return None

        if event.kind == 'confused' and context.focus_active:
            topic = str(context.task).strip()[:32]
            user_text = str(context.recent_user_text)[-160:]
            if any(word in user_text for word in ('卡住', '不懂', '不会', '报错', '没思路')):
                message = '刚才提到的难点，要一起拆成一小步吗？也可以先自己想想。'
            elif topic:
                message = f'学习“{topic}”时，如果这一步卡住了，要一起拆解吗？也可以先自己想想。'
            else:
                message = '如果这一步卡住了，要一起拆解吗？也可以先自己想想。'
            return FeedbackEvent(event.kind, message, event.mood, event.behavior_id)

        return event
