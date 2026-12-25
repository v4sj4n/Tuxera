"""Publish a single NV12 buffer to browsers using Linux video devices directly."""

import ctypes
import os
from pathlib import Path

import numpy as np
from gi.repository import GLib, GLibUnix

from effects import HEIGHT, WIDTH


class Loopback:
    def __init__(self, fps, on_usage, width=WIDTH, height=HEIGHT):
        self._width, self._height = width, height
        self._lib = ctypes.CDLL(str(Path(__file__).with_name("libtuxera.so")), use_errno=True)
        self._on_usage = on_usage
        self._frame = np.empty((height * 3 // 2, width), np.uint8)
        self._fd = os.open("/dev/video42", os.O_RDWR | os.O_NONBLOCK)
        try:
            if self._lib.configure(self._fd, width, height, fps) < 0:
                raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
            # A first write advertises capture capability with exclusive_caps=1.
            self.clear()
            self._watch = GLibUnix.fd_add_full(GLib.PRIORITY_DEFAULT, self._fd, GLib.IOCondition.PRI, self._usage)
        except Exception:
            os.close(self._fd)
            raise

    def _usage(self, fd, condition):
        active = self._lib.client_active(fd)
        if active < 0:
            raise SystemExit(1)  # reopen via systemd if the device disappeared
        self._on_usage(bool(active))
        return GLib.SOURCE_CONTINUE

    def push(self, y, uv):
        self._frame[: self._height] = y
        self._frame[self._height :] = uv.reshape(self._height // 2, self._width)
        os.write(self._fd, self._frame)

    def clear(self):
        # Overwrite the driver's ring so a new reader never sees the last call.
        self._frame[: self._height].fill(16)
        self._frame[self._height :].fill(128)
        for _ in range(int(Path("/sys/module/v4l2loopback/parameters/max_buffers").read_text())):
            os.write(self._fd, self._frame)

    def close(self):
        GLib.source_remove(self._watch)
        os.close(self._fd)
