"""Local camera model choices shared by the settings UI and sensor process."""
from dataclasses import dataclass


@dataclass(frozen=True)
class VisionProfile:
    label: str
    detector_file: str
    body_model: str | None = None
    slice_phones: bool = False
    head_model: str | None = None


DEFAULT_VISION_PROFILE = 'yolo26_rtmpose'
VISION_PROFILES = {
    DEFAULT_VISION_PROFILE: VisionProfile('YOLO26s + RTMPose-s（推荐）', 'phone_yolo26s.onnx', 'rtmpose', slice_phones=True),
    'yolo26_rtmpose_semiuhpe': VisionProfile('YOLO26s + RTMPose-s + SemiUHPE（大侧角）',
        'phone_yolo26s.onnx', 'rtmpose', slice_phones=True, head_model='semiuhpe'),
    'yolov8s': VisionProfile('YOLOv8s（轻量兼容）', 'phone_yolov8s.onnx'),
}

# Both body models are displayed in COCO-17 order. This threshold only controls
# the preview, because the two models' scores are not calibrated alike.
BODY_POINT_MIN_SCORE = .4
BODY_LINKS = ((0, 1), (0, 2), (1, 3), (2, 4), (5, 6), (5, 7), (6, 8),
              (7, 9), (8, 10), (5, 11), (6, 12), (11, 12), (11, 13),
              (12, 14), (13, 15), (14, 16))
