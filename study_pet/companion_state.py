"""Study phase, energy and interaction rhythm without UI dependencies."""
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class CompanionMood:
    phase: str
    energy: float
    rhythm: str
    label: str
    tone: str
    transition: bool = False
    action: str | None = None


_PHASES={
    'idle':('待开始','安静陪伴'), 'resting':('休息中','轻松'),
    'paused':('已暂停','耐心'), 'warming':('进入状态','轻声鼓励'),
    'drifting':('重新聚焦','温和提醒'), 'struggling':('攻克难点','拆解问题'),
    'tired':('需要休息','体贴'), 'focused':('专注中','简短鼓励'),
}
ENCOURAGEMENTS={
    'struggling':('先找出卡住的那一步，我们慢慢拆。','难题可以分小块，一次解决一块。'),
    'drifting':('回到眼前这个小目标就好。','先做下一步，注意力会慢慢回来。'),
    'tired':('已经投入不少时间了，休息一下也很好。','伸个懒腰，给自己一点恢复时间。'),
    'warming':('先开始五分钟，找到手感。','不用着急，先把第一步做出来。'),
    'focused':('你正在稳稳推进，继续这一小步。','保持现在的节奏就好。'),
    'paused':('准备好了再继续，我在这里。',),
    'resting':('好好休息，回来再继续。',),
    'idle':('今天想先完成哪一小步？',),
}


class CompanionStateMachine:
    def __init__(self):
        self.interactions=deque();self.phase=None;self.last_action_at=-float('inf')

    def note_interaction(self,now):
        self.interactions.append(float(now));self._prune(float(now))

    def _prune(self,now):
        while self.interactions and self.interactions[0]<now-600:self.interactions.popleft()

    def update(self,now,*,active,kind,paused,round_elapsed,streak_seconds,interval_seconds,
               confused_level,distracted_level):
        now=float(now);self._prune(now)
        energy=max(.05,min(1.,1.-max(0.,streak_seconds)/max(1.,interval_seconds*1.2)))
        count=len(self.interactions);rhythm='quiet' if count==0 else 'light' if count<=3 else 'lively'
        if not active:phase='idle'
        elif kind=='break':phase='resting'
        elif paused:phase='paused'
        elif round_elapsed<180:phase='warming'
        elif distracted_level>=1:phase='drifting'
        elif confused_level>=1:phase='struggling'
        elif energy<.3:phase='tired'
        else:phase='focused'
        transition=phase!=self.phase;previous=self.phase;self.phase=phase
        proposed={'tired':'stretch','drifting':'remind'}.get(phase)
        if phase=='focused' and previous=='struggling':proposed='encourage'
        action=proposed if transition and now-self.last_action_at>=180 else None
        if action:self.last_action_at=now
        label,tone=_PHASES[phase]
        return CompanionMood(phase,energy,rhythm,label,tone,transition,action)
