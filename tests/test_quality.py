"""Synthetic NV12 and camera lifecycle tests. No camera or desktop session needed."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import cv2
import numpy as np

from effects import Effects, portrait, protect_subject, studio_light
from owners import dim_room
from picture import Picture, sharpen
from tuxera_camera import Camera, output_size


def options(**overrides):
    defaults = dict(
        automatic=False,
        zoom=1,
        pan_x=0,
        pan_y=0,
        portrait=False,
        studio_light=False,
        sharpness=0,
        low_light=False,
        white_balance=False,
        saver=False,
    )
    return SimpleNamespace(**{**defaults, **overrides})


class PictureTests(TestCase):
    def setUp(self):
        self.y = np.full((180, 320), 100, np.uint8)
        self.uv = np.full((90, 160, 2), 128, np.uint8)

    def test_sharpness_preserves_flats_and_limits_overshoot(self):
        self.y[:, 160:] = 170
        out = sharpen(self.y, 0.7)
        self.assertEqual(out[50, 25], 100)
        self.assertLess(out[50, 159], 100)
        self.assertGreater(out[50, 160], 170)
        self.assertLessEqual(cv2.absdiff(out, self.y).max(), 9)

    def test_shadow_lift_and_color_noise(self):
        self.y.fill(50)
        self.uv[::2] = 145
        y, uv = Picture().apply(self.y, self.uv, options(low_light=True), None)
        self.assertGreater(y.mean(), 50)
        self.assertLess(uv.std(), self.uv.std())
        self.y.fill(210)
        y, uv = Picture().apply(self.y, self.uv, options(low_light=True), None)
        self.assertTrue(np.shares_memory(y, self.y))

    def test_white_balance_uses_neutral_surfaces(self):
        self.y.fill(170)
        self.uv[:] = (138, 122)
        pic = Picture()
        for _ in range(40):
            _, uv = pic.apply(self.y, self.uv, options(white_balance=True), None)
        self.assertLess(uv[0, 0, 0], 138)
        self.assertGreater(uv[0, 0, 1], 122)
        self.uv[:] = (190, 90)
        self.assertFalse(Picture._cast(self.y[::2, ::2], self.uv).any())

    def test_moving_arm_and_fingertips(self):
        mask = np.zeros(self.y.shape, np.float32)
        mask[50:, 120:210] = 1
        mask[110:120, 90:125] = 0.42
        self.uv[40:50, 75:85] = (105, 148)
        self.uv[55:59, 39:46] = (105, 148)
        motion = np.zeros_like(self.y)
        motion[110:120, 85:116] = 100
        motion[10:25, 12:80] = 100
        out = protect_subject(mask, self.y, self.uv, (0.5, 0.5), motion)
        self.assertGreater(out[115, 99], 0.94)
        self.assertGreater(out[115, 82], 0.9)
        self.assertEqual(out[18, 20], 0)
        self.assertTrue(np.all((out >= 0) & (out <= 1)))

    def test_skin_colored_wall_is_background(self):
        mask = np.zeros(self.y.shape, np.float32)
        mask[50:, 120:210] = 1
        self.uv[:] = (105, 148)
        out = protect_subject(mask, self.y, self.uv, (0.5, 0.5), None)
        self.assertGreater(out[120, 160], 0.94)
        self.assertLess(out[120, 95], 0.05)

    def test_portrait_only_blurs_background(self):
        self.y[::2] = 175
        mask = np.zeros_like(self.y, dtype=np.float32)
        mask[:, 100:220] = 1
        y, _ = portrait(self.y, self.uv, mask, 0.5)
        np.testing.assert_array_equal(y[:, 125:190], self.y[:, 125:190])
        self.assertLess(y[:, 0:65].std(), 1)

    def test_studio_light_preserves_highlights(self):
        self.y[0, :] = 235
        mask = np.ones_like(self.y, dtype=np.float32)
        out = studio_light(self.y, mask, 0.65, 1, (0.5, 0.5))
        self.assertGreater(out[90, 160], out[90, 0])
        self.assertGreater(out[90, 160], 100)
        self.assertEqual(out[0, 160], 235)

    def test_full_hd_and_manual_crop(self):
        y = np.full((1080, 1920), 88, np.uint8)
        uv = np.full((540, 960, 2), 130, np.uint8)
        effects = Effects(None, 1920, 1080)
        a, b = effects.process(y, uv, options())
        self.assertTrue(np.shares_memory(a, y))
        a, b = effects.process(y, uv, options(zoom=1.25, pan_x=1, pan_y=-1))
        self.assertEqual((a.shape, b.shape), (y.shape, uv.shape))


class LifecycleTests(TestCase):
    def test_ambient_hysteresis(self):
        self.assertTrue(dim_room(53))
        self.assertTrue(dim_room(89, True))
        self.assertFalse(dim_room(99, True))
        self.assertFalse(dim_room(51, False))
        self.assertTrue(dim_room(40, False))

    def test_defer_format_until_idle(self):
        settings = Mock()
        settings.get_boolean.side_effect = lambda key: key == "full-hd"
        self.assertEqual(output_size(settings), (1920, 1080))
        settings.get_boolean.side_effect = lambda key: True
        self.assertEqual(output_size(settings), (1280, 720))
        camera = Camera.__new__(Camera)
        camera._device_active = True
        camera._pw_active = False
        camera._input = None
        camera._restart = Mock()
        camera._apply_format()
        camera._restart.assert_not_called()
        camera._device_active = False
        camera._apply_format()
        camera._restart.assert_called_once()

    @patch("tuxera_camera.time.monotonic", return_value=10)
    def test_stall_recovery(self, now):
        camera = Camera.__new__(Camera)
        camera._recover = Mock()
        camera._last_frame = 6
        camera._count = 0
        self.assertTrue(camera._check_frames())
        camera._count = 12
        self.assertFalse(camera._check_frames())
        camera._recover.assert_called_once()
