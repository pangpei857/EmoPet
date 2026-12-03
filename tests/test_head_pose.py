import unittest

import numpy as np

from study_pet.head_pose import crop_head, euler_from_rotation, rotation_from_fisher
from study_pet.perception import Box, Observation, VisionSettings
from study_pet.vision_behavior import head_down


class HeadPoseTests(unittest.TestCase):
    def test_fisher_output_is_projected_to_proper_rotation(self):
        rotation = rotation_from_fisher(np.diag([2., 3., -4.]).reshape(1, 9))
        self.assertAlmostEqual(np.linalg.det(rotation), 1., places=6)
        self.assertTrue(np.allclose(rotation.T @ rotation, np.eye(3)))
        self.assertIsNone(rotation_from_fisher([float('nan')] * 9))

    def test_crop_rejects_cut_off_head(self):
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        self.assertIsNone(crop_head(frame, Box(.0, .0, .3, .3)))
        self.assertIsNotNone(crop_head(frame, Box(.3, .3, .7, .7)))

    def test_relative_head_pitch_needs_calibration_and_fresh_primary(self):
        face = Box(.3, .3, .7, .7)
        observation = Observation(1., faces=(face,), face_state='single', primary_face=0,
                                  head_model_enabled=True, head_pitch=30., head_yaw=0.,
                                  head_timestamp=1., asynchronous=True)
        self.assertIsNone(head_down(observation, VisionSettings()))
        self.assertTrue(head_down(observation, VisionSettings(neutral_head_pitch=10.)))
        self.assertFalse(head_down(observation, VisionSettings(neutral_head_pitch=20.)))
        self.assertIsNone(head_down(observation.freshened(2.), VisionSettings(neutral_head_pitch=10.)))


if __name__ == '__main__':
    unittest.main()
