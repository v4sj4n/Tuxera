"""Track a single face with Aurora's local YuNet detector. No face identities are stored."""

import logging
import math
from pathlib import Path

import cv2

MODEL = Path("/usr/share/aurora-camera-denoise/framing/face_detection_yunet_2023mar.onnx")
SIZE = (320, 180)
DETECT_EVERY = 3
HOLD = 30  # ~3 seconds at 10 detections/s before allowing a different subject


class FaceTracker:
    def __init__(self):
        self._detector = None
        self._failed = False
        self._skip = 0
        self._misses = 0
        self._center = None
        self._area = 0
        self._velocity = (0, 0)
        self._settled = 0

    def _detect(self, y, uv):
        if self._detector is None:
            self._detector = cv2.FaceDetectorYN.create(str(MODEL), "", SIZE, 0.78, 0.3, 50)
        small_y = cv2.resize(y, SIZE)
        small_uv = cv2.resize(uv, (SIZE[0] // 2, SIZE[1] // 2))
        image = cv2.cvtColorTwoPlane(small_y, small_uv, cv2.COLOR_YUV2BGR_NV12)
        _, faces = self._detector.detect(image)
        if faces is None:
            return []
        return [
            (float((x + w * 0.5) / SIZE[0]), float((y + h * 0.5) / SIZE[1]), float(w * h))
            for x, y, w, h in faces[:, :4]
            if min(w, h) >= 12
        ]

    @property
    def face(self):
        return self._center if self._misses < 3 else None

    def update(self, faces):
        if self._center is not None:
            cx, cy = self._center
            vx, vy = self._velocity

            def score(face):
                x, y, area = face
                # Prefer the same apparent size and direction during crossings.
                return math.hypot(x - cx - vx, y - cy - vy) + 0.065 * abs(math.log(area / self._area))

            candidates = [
                f for f in faces if math.dist(f[:2], self._center) <= 0.22 and 0.28 <= f[2] / self._area <= 3.6
            ]
            if candidates:
                x, y, area = min(candidates, key=score)
                dx, dy = x - cx, y - cy
                moved = math.hypot(dx, dy)
                self._settled = self._settled + 1 if moved < 0.009 else 0
                self._velocity = (dx * 0.55, dy * 0.55) if moved < 0.09 else (0, 0)
                if moved > 0.005:
                    self._center = (x, y)
                self._area = area
                self._misses = 0
                return
            self._misses += 1
            self._velocity = (0, 0)
            self._settled = 0
            # Keep the last crop indefinitely if the person leaves. Avoid
            # exposing more of the room when someone ducks out of frame.
            if self._misses < HOLD or not faces:
                return
        if faces:
            x, y, self._area = max(faces, key=lambda f: f[2])
            self._center = (x, y)
            self._misses = 0

    def target(self, y, uv, zoom, saver=False):
        if not self._skip and not self._failed:
            try:
                self.update(self._detect(y, uv))
            except (cv2.error, OSError) as error:
                logging.warning("Face detection unavailable: %s", error)
                self._failed = True
            self._skip = (6 if saver else 4) if self._settled >= 6 else DETECT_EVERY
        self._skip = max(0, self._skip - 1)
        if self._center is None or zoom <= 1:
            return (1.0, 0.0, 0.0)

        travel = 1 - 1 / zoom
        x, y = self._center
        return (zoom, max(-1, min(1, (2 * x - 1) / travel)), max(-1, min(1, (2 * y - 1) / travel)))
