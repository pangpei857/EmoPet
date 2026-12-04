"""Latest-frame scheduling. No Qt, camera access, or model imports."""
from dataclasses import dataclass, replace
import logging
import threading
import time

from .face_tracking import PrimaryFaceTracker
from .perception import Box


OBJECT_INTERVAL_SECONDS = 1 / 3


def _box_iou(a, b):
    ix1, iy1 = max(a.x1, b.x1), max(a.y1, b.y1)
    ix2, iy2 = min(a.x2, b.x2), min(a.y2, b.y2)
    inter = max(0., ix2 - ix1) * max(0., iy2 - iy1)
    if inter <= 0.:
        return 0.
    area_a = max(0., a.x2 - a.x1) * max(0., a.y2 - a.y1)
    area_b = max(0., b.x2 - b.x1) * max(0., b.y2 - b.y1)
    return inter / max(1e-6, area_a + area_b - inter)


class PhoneTemporalSmoother:
    """Smooth phone boxes across 3 Hz ticks and bridge single-frame detection flicker."""

    MAX_HOLD_SECONDS = 0.55

    def __init__(self):
        self._tracks = []  # list of {'box': Box, 'hits': int, 'missed': int, 'last_seen': float}

    def update(self, phones, timestamp):
        matched_tracks = set()
        next_tracks = []
        output = []
        for phone in phones:
            best_idx = None
            best_iou = 0.0
            for idx, track in enumerate(self._tracks):
                if idx in matched_tracks:
                    continue
                iou = _box_iou(phone, track['box'])
                if iou >= 0.25 and iou > best_iou:
                    best_iou = iou
                    best_idx = idx
            if best_idx is not None:
                matched_tracks.add(best_idx)
                prev = self._tracks[best_idx]
                pb = prev['box']
                smoothed = Box(
                    0.7 * phone.x1 + 0.3 * pb.x1,
                    0.7 * phone.y1 + 0.3 * pb.y1,
                    0.7 * phone.x2 + 0.3 * pb.x2,
                    0.7 * phone.y2 + 0.3 * pb.y2,
                    phone.score,
                )
                track = {'box': smoothed, 'hits': min(3, prev['hits'] + 1), 'missed': 0, 'last_seen': timestamp}
            else:
                smoothed = phone
                track = {'box': smoothed, 'hits': 1, 'missed': 0, 'last_seen': timestamp}
            next_tracks.append(track)
            output.append(smoothed)
        # Bridge at most one dropped tick for tracks already seen in >= 2 consecutive frames.
        for idx, track in enumerate(self._tracks):
            if idx in matched_tracks:
                continue
            if track['hits'] >= 2 and track['missed'] < 1 and 0. <= timestamp - track['last_seen'] <= self.MAX_HOLD_SECONDS:
                held = Box(track['box'].x1, track['box'].y1, track['box'].x2, track['box'].y2, track['box'].score * 0.9)
                next_tracks.append({'box': held, 'hits': track['hits'], 'missed': track['missed'] + 1, 'last_seen': track['last_seen']})
                output.append(held)
        self._tracks = next_tracks
        return tuple(output)


@dataclass(frozen=True)
class CapturedFrame:
    sequence: int
    timestamp: float
    image: object
    original_image: object | None = None


class LatestFrames:
    """One shared frame, overwritten by capture while inference is busy."""
    def __init__(self):
        self.condition=threading.Condition();self.frame=None;self.sequence=0

    def publish(self,image,timestamp,*,original_image=None):
        with self.condition:
            self.sequence+=1
            self.frame=CapturedFrame(self.sequence,timestamp,image,original_image)
            self.condition.notify_all()

    def next(self,after,stop):
        with self.condition:
            self.condition.wait_for(lambda:stop.is_set() or
                (self.frame is not None and self.frame.sequence>after),timeout=.1)
            if stop.is_set() or self.frame is None or self.frame.sequence<=after:return None
            return self.frame

    def wake(self):
        with self.condition:self.condition.notify_all()


class RateMeter:
    def __init__(self):self.previous=None;self.value=0.

    def tick(self,now):
        if self.previous is not None and now>self.previous:
            current=1/(now-self.previous)
            self.value=current if not self.value else .8*self.value+.2*current
        self.previous=now
        return self.value


class ParallelAnalysis:
    """Independent face/hand (15 Hz) and object/body (3 Hz) consumers."""
    def __init__(self,frames,features,phone,stop,emit,*,body=None,head=None):
        self.frames=frames;self.features=features;self.phone=phone
        self.stop=stop;self.emit=emit;self.phone_lock=threading.Lock()
        self.phone_result=None;self.threads=[]
        self.body = body
        self.head = head

    def start(self):
        for name,target in (('vision-face-hand',self.face_loop),('vision-phone',self.phone_loop)):
            thread=threading.Thread(target=self.guard,args=(target,),name=name,daemon=True)
            self.threads.append(thread);thread.start()

    def guard(self,target):
        try:target()
        except Exception:
            logging.exception('Local analysis thread failed')
            self.emit({'type':'error','text':'识别模块运行中断，请关闭后重新开启摄像头。'})
            self.stop.set();self.frames.wake()

    def phone_loop(self):
        sequence=0;rate=RateMeter();smoother=PhoneTemporalSmoother()
        while not self.stop.is_set():
            frame=self.frames.next(sequence,self.stop)
            if frame is None:continue
            sequence=frame.sequence;started=time.monotonic()
            if hasattr(self.phone,'detect_objects'):
                if frame.original_image is None:
                    phones,persons=self.phone.detect_objects(frame.image)
                else:
                    phones,persons=self.phone.detect_objects(frame.image,original_image=frame.original_image)
            else:phones,persons=self.phone.detect(frame.image),None
            phones = smoother.update(phones, frame.timestamp)
            object_finished = time.monotonic()
            body_points, body_ms = (), 0.
            # Run pose on the exact frame that produced the person crop. A
            # crowded frame never gets assigned an arbitrary student's skeleton.
            if self.body is not None and persons and len(persons) == 1 and not self.stop.is_set():
                body_points = self.body.estimate(frame.image, persons[0])
                body_ms = (time.monotonic() - object_finished) * 1000
            result=(frame.timestamp,phones,(object_finished-started)*1000,rate.tick(started),persons,body_points,body_ms)
            with self.phone_lock:self.phone_result=result
            self.stop.wait(max(0.,OBJECT_INTERVAL_SECONDS-(time.monotonic()-started)))

    def face_loop(self):
        sequence=0;rate=RateMeter();tracker=PrimaryFaceTracker()
        head_result=None;last_head_attempt=-float('inf')
        while not self.stop.is_set():
            frame=self.frames.next(sequence,self.stop)
            if frame is None:continue
            sequence=frame.sequence;started=time.monotonic()
            _,observation=self.features.analyze_features(frame.image,frame.timestamp)
            with self.phone_lock:phone=self.phone_result
            values={'asynchronous':True,'face_fps':rate.tick(started),'phone_fresh':phone is not None}
            if phone is not None:
                values.update(phone_timestamp=phone[0],phones=phone[1],phone_ms=phone[2],phone_fps=phone[3])
                if len(phone)>4 and phone[4] is not None:values.update(persons=phone[4],person_fresh=True)
                if len(phone)>6:values.update(body_points=phone[5],body_ms=phone[6])
            observation=replace(observation,**values).freshened(time.monotonic())
            observation=tracker.update(observation)
            if self.head is not None:
                if (observation.has_primary and observation.frame_ok
                        and started-last_head_attempt>=OBJECT_INTERVAL_SECONDS):
                    last_head_attempt=started
                    head_started=time.monotonic()
                    face=observation.faces[observation.primary_face]
                    angles=self.head.estimate(frame.image,face)
                    head_result=(observation.timestamp,observation.primary_id,angles,
                                 (time.monotonic()-head_started)*1000) if angles is not None else None
                if (head_result is not None and observation.has_primary
                        and head_result[1]==observation.primary_id
                        and 0<=observation.timestamp-head_result[0]<=.9):
                    observation=replace(observation,head_pitch=head_result[2][0],
                        head_yaw=head_result[2][1],head_roll=head_result[2][2],
                        head_timestamp=head_result[0],head_ms=head_result[3],head_model_enabled=True)
                else:
                    observation=replace(observation,head_model_enabled=True)
            if not self.stop.is_set():self.emit({'type':'observation','observation':observation})
            self.stop.wait(max(0.,1/15-(time.monotonic()-started)))

    def close(self):
        self.stop.set();self.frames.wake()
        for thread in self.threads:thread.join(1.)
        return not any(thread.is_alive() for thread in self.threads)
