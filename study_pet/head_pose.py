"""Local ONNX inference for the optional SemiUHPE head-pose profile.

The network produces a 3x3 matrix-Fisher parameter. Its nearest proper
rotation is computed here without any upstream training/runtime imports.
"""
import math

import cv2
import numpy as np


MODEL_FILE = 'semiuhpe_resnet50.onnx'
_MEAN = np.array((.485, .456, .406), dtype=np.float32).reshape(3, 1, 1)
_STD = np.array((.229, .224, .225), dtype=np.float32).reshape(3, 1, 1)


def crop_head(frame, face):
    """Make a square head crop from the single tracked face, with surrounding context."""
    height, width = frame.shape[:2]
    x1, y1, x2, y2 = face.x1 * width, face.y1 * height, face.x2 * width, face.y2 * height
    size = max(x2 - x1, y2 - y1) * 1.55
    if size < 24:
        return None
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2 - .08 * size
    left, top = round(cx - size / 2), round(cy - size / 2)
    right, bottom = round(cx + size / 2), round(cy + size / 2)
    if max(-left, -top, right - width, bottom - height) > size * .2:
        return None
    crop = frame[max(0, top):min(height, bottom), max(0, left):min(width, right)]
    if crop.size == 0:
        return None
    return cv2.copyMakeBorder(crop, max(0, -top), max(0, bottom-height),
                              max(0, -left), max(0, right-width), cv2.BORDER_REPLICATE)


def rotation_from_fisher(output):
    matrix = np.asarray(output, dtype=np.float64).reshape(3, 3)
    if not np.isfinite(matrix).all():
        return None
    u, _, vt = np.linalg.svd(matrix)
    correction = np.diag((1., 1., np.linalg.det(u @ vt)))
    return u @ correction @ vt


def euler_from_rotation(rotation):
    """Return pitch, yaw, roll in the full-range convention used by SemiUHPE."""
    matrix = rotation.T
    yaw = math.degrees(math.asin(max(-1., min(1., float(matrix[0, 2])))))
    pitch = math.degrees(math.atan2(-matrix[1, 2], matrix[2, 2])) - 180.
    roll = math.degrees(math.atan2(-matrix[0, 1], matrix[0, 0]))
    wrap = lambda angle: (angle + 180.) % 360. - 180.
    return wrap(pitch), wrap(yaw), wrap(roll)


class SemiUHPEHead:
    def __init__(self, model_path):
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model_path), sess_options=options,
                                            providers=['CPUExecutionProvider'])
        self.input_name = self.session.get_inputs()[0].name

    def estimate(self, frame, face):
        crop = crop_head(frame, face)
        if crop is None:
            return None
        rgb = cv2.cvtColor(cv2.resize(crop, (224, 224)), cv2.COLOR_BGR2RGB)
        tensor = rgb.astype(np.float32).transpose(2, 0, 1) / 255.
        tensor = np.ascontiguousarray(((tensor - _MEAN) / _STD)[None])
        output = self.session.run(None, {self.input_name: tensor})[0]
        rotation = rotation_from_fisher(output)
        return euler_from_rotation(rotation) if rotation is not None else None

    def close(self):
        self.session = None
