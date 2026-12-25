"""Offline regression tests. Run with PYTHONPATH=service python -m unittest discover -s tests."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from gi.repository import GLib

from effects import Effects
from framing import HOLD, FaceTracker
from owners import CameraGraph, Owners, dim_room
from tuxera_camera import Camera


class TrackingTests(unittest.TestCase):
    def setUp(self):
        self.tracker = FaceTracker()
        self.tracker._detect = Mock()

    def target(self, *faces):
        self.tracker._detect.return_value = faces
        self.tracker._skip = 0
        return self.tracker.target(None, None, 1.5)

    def test_projection_and_steady_size(self):
        for face in [(0.61, 0.43, 300), (0.61, 0.43, 900)]:
            zoom, x, y = self.target(face)
            self.assertEqual(zoom, 1.5)
            for pos, pan in zip(face[:2], (x, y), strict=True):
                self.assertAlmostEqual(pos * zoom - (1 + pan) * (zoom - 1) / 2, 0.5)

    def test_dropout_and_new_face(self):
        self.assertEqual(self.target(), (1, 0, 0))
        view = self.target((0.42, 0.5, 90))
        self.assertEqual(view, self.target((0.42, 0.5, 90), (0.75, 0.5, 180)))
        for _ in range(HOLD - 1):
            self.assertEqual(view, self.target())
        self.assertEqual(view, self.target())
        self.assertIsNone(self.tracker.face)
        self.assertNotEqual(view, self.target((0.80, 0.50, 100)))

    def test_crossing_and_hold(self):
        self.target((0.42, 0.5, 200))
        self.target((0.46, 0.5, 200))
        self.target((0.46, 0.5, 65), (0.50, 0.5, 190))
        self.assertEqual(self.tracker.face, (0.50, 0.5))
        for _ in range(HOLD - 1):
            self.assertEqual(self.target((0.92, 0.5, 90)), (1.5, 0, 0))

    def test_clamp(self):
        self.assertEqual(self.target((0.91, 0.14, 120)), (1.5, 1, -1))

    def test_native_crop_matches_chroma(self):
        effects = Effects(None)
        y = np.zeros((1080, 1920), np.uint8)
        uv = np.zeros((540, 960, 2), np.uint8)
        y[360, 640] = 100
        uv[180, 320, 0] = 123
        look = SimpleNamespace(
            automatic=False,
            zoom=1.5,
            pan_x=1,
            pan_y=1,
            studio_light=False,
            portrait=False,
            sharpness=0,
            white_balance=False,
            low_light=False,
            saver=False,
        )
        out_y, out_uv = effects.process(y, uv, look)
        self.assertEqual(out_y[0, 0], 100)
        self.assertEqual(out_uv[0, 0, 0], 123)
        self.assertTrue(np.shares_memory(out_y, y))


class CameraTests(unittest.TestCase):
    def test_client_and_link_lifecycle(self):
        graph = CameraGraph()
        pid = os.getpid() + 10
        graph.nodes = {1: {"media.class": "Video/Source"}, 2: {"media.class": "Stream/Input/Video", "client.id": 4}}
        graph.clients = {4: {"application.process.id": pid, "pipewire.sec.pid": 42}}
        graph.update(
            [
                {
                    "type": "PipeWire:Interface:Link",
                    "id": 3,
                    "info": {"output-node-id": 1, "input-node-id": 2, "state": "active"},
                }
            ]
        )
        self.assertEqual(graph.consumers(), {pid})
        graph.nodes[1]["media.role"] = "Screen"
        self.assertEqual(graph.consumers(), set())
        graph.nodes[1]["media.role"] = "Camera"
        graph.update([{"type": "PipeWire:Interface:Link", "id": 3, "info": {"state": "paused"}}])
        self.assertEqual(graph.consumers(), set())
        graph.update([{"id": 3, "info": None}])
        self.assertFalse(graph.links)

    def test_set_checks_values(self):
        settings = Mock()
        settings.get_value.side_effect = lambda key: GLib.Variant("d" if key == "zoom" else "b", 1)
        settings.get_property.return_value.get_key.return_value.range_check.side_effect = lambda value: (
            not isinstance(value.unpack(), float) or 1 <= value.unpack() <= 3
        )
        owner = Owners.__new__(Owners)
        owner._settings, owner._keys = settings, ["zoom", "enabled"]
        for key, text in [("zoom", "2"), ("zoom", "1.5"), ("enabled", "false")]:
            self.assertTrue(owner._set(key, text))
        for key, text in [
            ("zoom", "9"),
            ("zoom", "true"),
            ("enabled", "1"),
            ("enabled", '"no"'),
            ("other", "1"),
            ("zoom", "NaN"),
            ("zoom", "{"),
        ]:
            self.assertFalse(owner._set(key, text), (key, text))

    def test_switched_off_leaves_frames_alone(self):
        settings = Mock()
        settings.get_boolean.side_effect = lambda key: key != "enabled"
        camera = Camera.__new__(Camera)
        camera._settings, camera._width, camera._height = settings, 1280, 720
        camera._read_look()
        self.assertFalse(camera._needs_sharp())
        y = np.random.default_rng(1).integers(16, 90, (720, 1280), np.uint8)
        uv = np.full((360, 640, 2), 140, np.uint8)
        out_y, out_uv = Effects(None).process(y, uv, camera._look)
        self.assertTrue(np.shares_memory(out_y, y) and np.shares_memory(out_uv, uv))
        np.testing.assert_array_equal(out_y, y)

    @patch("owners.Path.glob")
    def test_ambient(self, glob):
        sensor = Mock()
        glob.return_value = [sensor]
        sensor.read_text.side_effect = ["10", "400", OSError()]
        self.assertTrue(dim_room())
        self.assertFalse(dim_room())
        self.assertFalse(dim_room())

    def test_preview_rejects_other_clients(self):
        owner = Owners.__new__(Owners)
        owner._shells = {"org.gnome.Shell": ":1.24", "org.kde.plasmashell": None}
        invocation = Mock()
        owner._call(None, ":1.45", None, None, "Preview", None, invocation)
        invocation.return_dbus_error.assert_called_once()
        invocation.return_value.assert_not_called()
