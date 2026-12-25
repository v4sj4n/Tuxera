#!/usr/bin/env python3
"""The "Tuxera" camera: the built-in camera with Center Stage, Portrait, Studio Light and more.

It sits behind aurora-camera-denoise, which removes noise before local face tracking.
The real camera is open only while an app uses this one.
"""

import argparse
import json
import logging
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import cv2
import gi
import numpy as np

gi.require_version("Gst", "1.0")
gi.require_version("GstVideo", "1.0")
from gi.repository import Gio, GLib, GLibUnix, Gst, GstVideo  # noqa: E402

from effects import HEIGHT, WIDTH, Effects  # noqa: E402
from framing import FaceTracker  # noqa: E402
from loopback import Loopback  # noqa: E402
from owners import CameraGraph, Owners  # noqa: E402

BUS_NAME = "com.vasjan.Tuxera"
SCHEMA = "org.gnome.shell.extensions.tuxera"
NODE = "tuxera_camera"
FPS = 30
# Apps close and reopen the camera while they negotiate; keep it open across that.
STOP_DELAY_MS = 1500
CONTROL = "aurora-camera-denoise"
# With Tuxera switched off, frames pass through untouched. Ending the stream would break running calls.
PLAIN = SimpleNamespace(
    automatic=False,
    sharpness=0,
    low_light=False,
    white_balance=False,
    saver=False,
    zoom=1.0,
    pan_x=0.0,
    pan_y=0.0,
    portrait=False,
    portrait_strength=0,
    studio_light=False,
    studio_light_strength=0,
)

log = logging.getLogger("tuxera")


def open_settings(directory):
    source = Gio.SettingsSchemaSource.new_from_directory(str(directory), Gio.SettingsSchemaSource.get_default(), False)
    return Gio.Settings.new_full(source.lookup(SCHEMA, True), None, None)


def planes(buffer, info, width, height):
    """Views of the Y and UV planes of a mapped NV12 buffer, which may have padded rows."""
    meta = GstVideo.buffer_get_video_meta(buffer)
    strides = meta.stride[:2] if meta else (width, width)
    offsets = meta.offset[:2] if meta else (0, width * height)
    data = np.frombuffer(info.data, np.uint8)

    def view(offset, stride, rows):
        # The last row may stop short of its full stride.
        return np.ndarray((rows, width), dtype=np.uint8, buffer=data, offset=offset, strides=(stride, 1))

    return (
        view(offsets[0], strides[0], height),
        view(offsets[1], strides[1], height // 2).reshape(height // 2, width // 2, 2),
    )


class Graph(threading.Thread):
    """Follows PipeWire: whether our camera is in use, and which node is the real one."""

    def __init__(self, on_change):
        super().__init__(daemon=True)
        self._on_change = on_change
        self._graph = CameraGraph()
        self._last = None

    def run(self):
        process = subprocess.Popen(["pw-dump", "--monitor", "--no-colors"], stdout=subprocess.PIPE, text=True)
        lines = []
        for line in process.stdout:
            lines.append(line)
            if line.rstrip() == "]":
                self._update(json.loads("".join(lines)))
                lines = []
        GLib.idle_add(self._on_change, None, None, set())

    def _update(self, objects):
        self._graph.update(objects)
        nodes = self._graph.nodes.values()
        in_use = any(n.get("node.name") == NODE and n.get("state") == "running" for n in nodes)
        filtered = next((n["node.name"] for n in nodes if n.get("aurora.camera-denoise") == "output"), "")
        state = in_use, filtered, self._graph.consumers()
        if state != self._last:
            self._last = state
            GLib.idle_add(self._on_change, *state)


def output_size(settings):
    if settings.get_boolean("full-hd") and not settings.get_boolean("battery-saver"):
        return 1920, 1080
    return WIDTH, HEIGHT


class Camera:
    def __init__(self, settings, effects, test_source=None, restart=None):
        self._restart = restart
        self._width, self._height = effects.width, effects.height
        self._format_timer = 0
        self._watchdog = 0
        self._retry = 0
        self._settings = settings
        self._owners = Owners(settings)
        self._effects = effects
        self._test_source = test_source
        self._source_node = ""
        self._pw_active = False
        self._device_active = False
        self._device = None
        self._device_lock = threading.Lock()
        self._input = None
        self._sharp = False
        self._stop_timer = 0
        self._count = 0
        self._busy = 0.0

        settings.connect("changed", self._on_setting)
        self._read_look()
        self._create_output()
        if Path("/dev/video42").exists() and not self._test_source:
            try:
                self._device = Loopback(FPS, self._on_device, self._width, self._height)
                log.info("Tuxera available on /dev/video42")
            except OSError as error:
                log.warning("PipeWire only, could not start Tuxera video device: %s", error)

    def _create_output(self):
        self._output = Gst.parse_launch(
            f"appsrc name=src is-live=true do-timestamp=true format=time block=false "
            f"max-buffers=2 leaky-type=downstream "
            f"caps=video/x-raw,format=NV12,width={self._width},height={self._height},framerate={FPS}/1,"
            f"colorimetry=bt709,pixel-aspect-ratio=1/1 "
            # GStreamer exports NV12 as two PipeWire blocks. WebRTC requires
            # one contiguous frame. Only convert when a PipeWire app connects.
            f"! videoconvert ! video/x-raw,format=YUY2 "
            # Let the sink copy the packed frame into its own buffers. Using
            # its pool upstream stalled the graph once all 16 slots were used.
            f"! pipewiresink name=sink mode=provide sync=false use-bufferpool=false"
        )
        properties = Gst.Structure.from_string(
            f"props,media.class=Video/Source,media.role=Camera,node.name={NODE},"
            f"node.description=Tuxera,node.nick=Tuxera"
        )[0]
        self._output.get_by_name("sink").set_property("stream-properties", properties)
        self._appsrc = self._output.get_by_name("src")
        self._pool = Gst.BufferPool.new()
        config = self._pool.get_config()
        Gst.BufferPool.config_set_params(
            config, self._appsrc.get_property("caps"), self._width * self._height * 3 // 2, 2, 0
        )
        if not self._pool.set_config(config) or not self._pool.set_active(True):
            raise RuntimeError("Could not allocate video buffers")
        self._watch_errors(self._output)
        self._output.set_state(Gst.State.PLAYING)
        # The camera appears to apps once the format is known, which takes a first frame.
        self._push_black()

    def _watch_errors(self, pipeline):
        bus = pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", self._on_error, pipeline)
        bus.connect("message::eos", self._on_error, pipeline)

    def _on_error(self, _bus, message, pipeline):
        if pipeline is not self._input and pipeline is not self._output:
            return
        if message.type == Gst.MessageType.EOS:
            log.warning("Unexpected end of camera stream")
        else:
            error, _debug = message.parse_error()
            log.error("%s", error.message)
        if pipeline is self._output:
            sys.exit(1)  # systemd starts us again
        self._recover()

    def _recover(self):
        self._stop()
        if not self._retry:
            self._retry = GLib.timeout_add(1500, self._retry_source)

    def _retry_source(self):
        self._retry = 0
        return self._sync()

    def _check_frames(self):
        timeout = 3 if self._count else 6
        if time.monotonic() - self._last_frame > timeout:
            log.warning("No camera frames for %d seconds, reopening input", timeout)
            self._watchdog = 0
            self._recover()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _read_look(self):
        s = self._settings
        if not s.get_boolean("enabled"):
            self._look = PLAIN
            return
        automatic = s.get_boolean("center-stage")
        self._look = SimpleNamespace(
            automatic=automatic,
            sharpness=s.get_double("sharpness"),
            low_light=s.get_boolean("low-light"),
            white_balance=s.get_boolean("white-balance"),
            saver=s.get_boolean("battery-saver"),
            zoom=s.get_double("tracking-zoom" if automatic else "zoom"),
            pan_x=0.0 if automatic else s.get_double("pan-x"),
            pan_y=0.0 if automatic else s.get_double("pan-y"),
            portrait=s.get_boolean("portrait"),
            portrait_strength=s.get_double("portrait-strength"),
            studio_light=s.get_boolean("studio-light"),
            studio_light_strength=s.get_double("studio-light-strength"),
        )

    def _on_setting(self, _settings, key):
        self._read_look()
        if key in ("full-hd", "battery-saver"):
            self._schedule_format()
        if (self._pw_active or self._device_active) and self._input and not self._sharp and self._needs_sharp():
            self._stop()
            self._start()

    def _schedule_format(self):
        # Both virtual cameras advertise a fixed format. Re-publish them
        # together only after all applications finish using the old one.
        if self._format_timer:
            GLib.source_remove(self._format_timer)
            self._format_timer = 0
        if self._restart and output_size(self._settings) != (self._width, self._height):
            self._format_timer = GLib.timeout_add(1800, self._apply_format)

    def _apply_format(self):
        self._format_timer = 0
        if not (self._device_active or self._pw_active or self._input):
            self._restart()
        return GLib.SOURCE_REMOVE

    def _disable_aurora_crop(self):
        if not self._source_node or self._test_source:
            return
        try:
            result = subprocess.run([CONTROL, "--ctl", "framing=off"], capture_output=True, text=True, timeout=5)
            if result.returncode:
                log.warning("Center Stage: %s", result.stderr.strip())
        except (OSError, subprocess.TimeoutExpired) as error:
            log.warning("Center Stage: %s", error)

    def on_graph(self, in_use, source_node, pids):
        if in_use is None:
            log.error("lost PipeWire")
            sys.exit(1)
        self._owners.streams_changed(pids)
        if source_node == self._source_node and in_use == self._pw_active:
            return
        if source_node != self._source_node:
            self._source_node = source_node
            log.info("camera: %s", source_node or "none")
            self._disable_aurora_crop()  # Tracking requires the whole sensor image.
            if self._input:
                self._stop()
        self._pw_active = in_use
        self._sync()

    def _on_device(self, active):
        if self._device_active == active:
            return
        # The appsink callback runs on a different thread. Finish any
        # in-flight write before clearing the last reader's frames.
        with self._device_lock:
            self._device_active = active
            if not active:
                self._device.clear()
        self._owners.device_changed(active)
        self._sync()

    def _sync(self):
        self._owners.streaming(self._pw_active or self._device_active)
        if self._pw_active or self._device_active:
            if self._stop_timer:
                GLib.source_remove(self._stop_timer)
                self._stop_timer = 0
            if not self._input and not self._retry:
                self._start()
        elif self._input and not self._stop_timer:
            self._stop_timer = GLib.timeout_add(STOP_DELAY_MS, self._stop_later)
        if not (self._pw_active or self._device_active):
            self._schedule_format()
        return GLib.SOURCE_REMOVE

    def _needs_sharp(self):
        """Cropping needs a larger picture. Otherwise the output's size saves power, mostly in the denoiser."""
        return self._width == 1920 or (not self._look.saver and (self._look.automatic or self._look.zoom > 1.001))

    def _start(self):
        self._sharp = self._needs_sharp()
        width, height = (1920, 1080) if self._sharp else (WIDTH, HEIGHT)
        if self._test_source:
            source = self._test_source
        elif self._source_node:
            source = (
                f"pipewiresrc target-object={self._source_node} do-timestamp=true "
                f"stream-properties=props,media.class=Stream/Input/Video,media.role=Camera "
                f"! video/x-raw,format=NV12,width={width},height={height},framerate={FPS}/1"
            )
        else:
            # on_graph will retry when Aurora publishes the camera.
            return
        self._count, self._busy, self._began = 0, 0.0, time.monotonic()
        self._last_frame = self._began
        self._first_frame = None
        self._watchdog = GLib.timeout_add(1000, self._check_frames)
        self._input = Gst.parse_launch(
            f"{source} ! appsink name=sink emit-signals=true sync=false max-buffers=1 drop=true"
        )
        self._input.get_by_name("sink").connect("new-sample", self._on_frame)
        self._watch_errors(self._input)
        self._input.set_state(Gst.State.PLAYING)
        log.info("camera on, %dx%d", width, height)

    def _stop_later(self):
        self._stop_timer = 0
        self._stop()
        return GLib.SOURCE_REMOVE

    def _stop(self):
        if not self._input:
            return
        if self._watchdog:
            GLib.source_remove(self._watchdog)
            self._watchdog = 0
        self._input.get_bus().remove_signal_watch()
        self._input.set_state(Gst.State.NULL)
        self._input = None
        self._effects.reset()
        if self._first_frame is not None:
            seconds = max(0.001, self._last_frame - self._first_frame)
            log.info(
                "camera off after %d frames, %.1f fps, %.1f ms/frame, first frame %.0f ms",
                self._count,
                (self._count - 1) / seconds,
                1000 * self._busy / self._count,
                1000 * (self._first_frame - self._began),
            )

    def _recenter(self, look, x, y):
        if self._look is look and (self._device_active or self._pw_active):
            self._settings.set_double("pan-x", float(x))
            self._settings.set_double("pan-y", float(y))
        return GLib.SOURCE_REMOVE

    def _on_frame(self, sink):
        sample = sink.emit("pull-sample")
        if sample is None:
            return Gst.FlowReturn.EOS
        if not (self._device_active or self._pw_active):
            return Gst.FlowReturn.OK
        began = time.perf_counter()
        structure = sample.get_caps().get_structure(0)
        buffer = sample.get_buffer()
        ok, info = buffer.map(Gst.MapFlags.READ)
        if not ok:
            return Gst.FlowReturn.OK
        try:
            y, uv = planes(buffer, info, structure["width"], structure["height"])
            look = self._look
            if self._owners.recenter.is_set():
                self._owners.recenter.clear()
                if not look.automatic and look.zoom > 1:
                    zoom, x, y_pos = FaceTracker().target(y, uv, look.zoom)
                    if zoom > 1:
                        GLib.idle_add(self._recenter, look, x, y_pos)
            y, uv = self._effects.process(y, uv, look)
            self._owners.preview(y, uv)
            # Uncropped planes can be views of the mapped buffer.
            with self._device_lock:
                if self._device_active:
                    self._device.push(y, uv)
            if self._pw_active:
                self._push(y, uv)
        finally:
            buffer.unmap(info)
        self._last_frame = time.monotonic()
        if not self._count:
            self._first_frame = self._last_frame
        self._count += 1
        self._busy += time.perf_counter() - began
        return Gst.FlowReturn.OK

    def _push(self, y, uv):
        status, frame = self._pool.acquire_buffer(None)
        if status != Gst.FlowReturn.OK:
            return
        ok, mapping = frame.map(Gst.MapFlags.WRITE)
        if not ok:
            return
        try:
            data = np.frombuffer(mapping.data, np.uint8).reshape(-1, self._width)
            data[: self._height] = y
            data[self._height :] = uv.reshape(self._height // 2, self._width)
        finally:
            frame.unmap(mapping)
        self._appsrc.emit("push-buffer", frame)

    def _push_black(self):
        self._push(
            np.full((self._height, self._width), 16, np.uint8), np.full((self._height // 2, self._width), 128, np.uint8)
        )

    def close(self):
        self._stop()
        self._output.set_state(Gst.State.NULL)
        self._pool.set_active(False)
        if self._device:
            self._device.close()


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--schemas",
        type=Path,
        default=here.parent / "extension/schemas",
        help="directory with the compiled settings schema",
    )
    parser.add_argument("--model", type=Path, default=here / "models/selfie_landscape.onnx")
    parser.add_argument(
        "--test-source", metavar="PIPELINE", help="a GStreamer source to use instead of the camera; must end in NV12"
    )
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    # More threads would use more power without being needed for 30 frames a second.
    cv2.setNumThreads(1)
    Gst.init(None)
    loop = GLib.MainLoop()

    settings = open_settings(options.schemas)
    size = output_size(settings)
    log.info("Publishing Tuxera at %dx%d", *size)

    def restart():
        log.info("Switching output resolution")
        loop.quit()

    camera = Camera(settings, Effects(options.model, *size), options.test_source, restart)
    Graph(camera.on_graph).start()

    def on_name_lost(*_args):
        log.error("already running")
        loop.quit()

    Gio.bus_own_name(Gio.BusType.SESSION, BUS_NAME, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, None, None, on_name_lost)
    for number in (signal.SIGINT, signal.SIGTERM):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, number, loop.quit)
    loop.run()
    camera.close()
    if size != output_size(settings):
        sys.exit(75)


if __name__ == "__main__":
    main()
