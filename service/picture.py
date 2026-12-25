"""Lightweight luminance and chroma corrections on limited-range NV12."""

from functools import lru_cache

import cv2
import numpy as np


@lru_cache(maxsize=8)
def detail_table(amount):
    # Ignore tiny variations (sensor noise) and cap overshoot at strong edges.
    delta = np.arange(256) - 128
    gain = np.clip((abs(delta) - 2) * 1.7 * amount, 0, 12 * amount)
    return np.rint(128 + np.sign(delta) * gain).astype(np.uint8)


def sharpen(y, amount):
    low = cv2.GaussianBlur(y, (5, 5), 1.15)
    detail = cv2.addWeighted(y, 1, low, -1, 128)
    cv2.LUT(detail, detail_table(amount), dst=detail)
    out = cv2.addWeighted(y, 1, detail, 1, -128)
    np.clip(out, 16, 235, out=out)
    return out


class Picture:
    def __init__(self):
        self._frame = 0
        self._light = None
        self._balance = np.zeros(2)
        self._darkness = 0
        self._lift = None

    @staticmethod
    def _cast(sample, chroma):
        # Estimate from bright, nearly neutral surfaces only. Keep the
        # correction small so a colorful wall cannot tint the whole picture.
        neutral = cv2.inRange(chroma, (111, 111), (145, 145))
        neutral &= cv2.inRange(sample, 115, 224)
        if cv2.countNonZero(neutral) < sample.size * 0.04:
            return np.zeros(2)
        return np.clip(128 - np.array(cv2.mean(chroma, mask=neutral)[:2]), -6, 6)

    def apply(self, y, uv, look, face):
        if self._frame % 6 == 0:
            sample = cv2.resize(y, (96, 54), interpolation=cv2.INTER_AREA)
            level = cv2.mean(sample)[0]
            if face is not None:
                x, v = round(face[0] * 96), round(face[1] * 54)
                level = cv2.mean(sample[max(0, v - 4) : v + 5, max(0, x - 4) : x + 5])[0]
            self._light = level if self._light is None else self._light * 0.84 + level * 0.16
            if look.white_balance:
                chroma = cv2.resize(uv, (96, 54), interpolation=cv2.INTER_AREA)
                self._balance += 0.16 * (self._cast(sample, chroma) - self._balance)
            else:
                self._balance.fill(0)
            self._darkness = float(np.clip((104 - self._light) / 60, 0, 1))
            levels = np.clip((np.arange(256) - 16) / 219, 0, 1)
            self._lift = np.rint(16 + 219 * levels ** (1 - 0.16 * self._darkness)).astype(np.uint8)
        self._frame += 1
        if look.low_light and self._darkness > 0.05:
            y = cv2.LUT(y, self._lift)
            # Aurora already filters luma on the ANE. Only reduce colored speckles.
            blend = 0.55 * self._darkness
            uv = cv2.addWeighted(uv, 1 - blend, cv2.blur(uv, (3, 3)), blend, 0)
        if look.white_balance and np.max(np.abs(self._balance)) >= 0.5:
            uv = cv2.add(uv, tuple(float(round(c)) for c in self._balance))
        if look.sharpness > 0:
            y = sharpen(y, look.sharpness * (1 - 0.55 * self._darkness))
        return y, uv

    @property
    def studio_gain(self):
        # Avoid washing out already well-lit faces.
        return float(np.clip((190 - self._light) / 80, 0.12, 1.1))
