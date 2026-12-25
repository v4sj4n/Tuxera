"""The effects, on NV12 frames: a full-size Y plane and a half-size interleaved UV plane."""

import cv2
import numpy as np

from framing import FaceTracker
from picture import Picture

WIDTH, HEIGHT = 1280, 720
MASK_SIZE = (256, 144)
WORK_SIZE = (320, 180)
# A mask is reused while no part of the picture changes by more than this many levels...
STILL = 1.5
# ...but not for longer than this many frames.
MAX_REUSE = 5
# How much of the picture away from the person may match their skin color before it is ignored.
SKIN_ELSEWHERE = 0.06


class Effects:
    def __init__(self, model_path, width=WIDTH, height=HEIGHT):
        self.width, self.height = width, height
        self._model_path = str(model_path)
        self.reset()

    def reset(self):
        """Forgets the previous frames and frees the model. Call when the camera stops."""
        self._model = None
        self._view = None
        self._tracker = None
        self._mask = None
        self._picture = Picture()
        self._face = None

    def _load(self):
        import onnxruntime  # Takes much memory, so only once an effect needs it.

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1
        self._model = onnxruntime.InferenceSession(self._model_path, options, providers=["CPUExecutionProvider"])
        self._input = self._model.get_inputs()[0].name

    def process(self, y, uv, look):
        y, uv = self._crop(y, uv, look)
        if look.sharpness or look.low_light or look.white_balance or look.studio_light:
            y, uv = self._picture.apply(y, uv, look, self._face)
        if not (look.portrait or look.studio_light):
            self._mask = None
            return y, uv
        mask = self._person(y, uv, look.saver)
        if look.studio_light:
            y = studio_light(y, mask, look.studio_light_strength, self._picture.studio_gain, self._face)
        if look.portrait and look.portrait_strength > 0:
            y, uv = portrait(y, uv, mask, look.portrait_strength)
        return y, uv

    def _crop(self, y, uv, look):
        """Follow a moving subject quickly, then settle gently at the center."""
        if look.automatic or look.studio_light or look.portrait:
            if self._tracker is None:
                self._tracker = FaceTracker()
            tracking = self._tracker.target(y, uv, look.zoom, look.saver or not look.automatic)
        else:
            self._tracker = None
        target = np.array(tracking if look.automatic else (look.zoom, look.pan_x, look.pan_y), dtype=float)
        if self._view is None:
            self._view = target
        delta = target - self._view
        speed = min(0.45, 0.16 + np.max(np.abs(delta[1:])) * 0.5)
        self._view += delta * speed
        zoom, pan_x, pan_y = self._view
        height, width = y.shape
        self._face = None
        if self._tracker and self._tracker.face:
            fx, fy = self._tracker.face
            x = fx * zoom - (1 + pan_x) * (zoom - 1) / 2
            v = fy * zoom - (1 + pan_y) * (zoom - 1) / 2
            if 0 <= x <= 1 and 0 <= v <= 1:
                self._face = (x, v)

        # Quantize to chroma pairs, then use OpenCV's vectorized resize.
        # The native 1080p -> 720p 1.5x crop remains a zero-copy view.
        scale = min(width / self.width, height / self.height) / zoom
        w = min(width, 2 * round(self.width * scale / 2))
        h = min(height, 2 * round(self.height * scale / 2))
        left = 2 * round((width - w) * (pan_x + 1) / 4)
        top = 2 * round((height - h) * (pan_y + 1) / 4)
        y = y[top : top + h, left : left + w]
        uv = uv[top // 2 : (top + h) // 2, left // 2 : (left + w) // 2]
        if (w, h) == (self.width, self.height):
            return y, uv
        return cv2.resize(y, (self.width, self.height)), cv2.resize(uv, (self.width // 2, self.height // 2))

    def _person(self, y, uv, saver):
        """How much each pixel belongs to a person, 0 to 1, on a fixed working grid."""
        # Shrinking by whole factors first is several times faster than going to the model's size directly.
        size = WORK_SIZE
        small_y = cv2.resize(y, size, interpolation=cv2.INTER_AREA)
        if self._mask is not None:
            motion = cv2.absdiff(small_y, self._seen)
            blocks = cv2.resize(motion, (32, 18), interpolation=cv2.INTER_AREA)
            peak = blocks.max()
            reuse = (10 if saver else MAX_REUSE) if peak <= STILL else (2 if saver else 1)
            if peak < (11 if saver else 6) and self._reused < reuse:
                self._reused += 1
                return self._refined
        else:
            motion = None
        self._reused = 0
        self._seen = small_y
        small_uv = cv2.resize(uv, (size[0] // 2, size[1] // 2), interpolation=cv2.INTER_AREA)
        if self._model is None:
            self._load()
        rgb = cv2.cvtColorTwoPlane(small_y, small_uv, cv2.COLOR_YUV2RGB_NV12)
        rgb = cv2.resize(rgb, MASK_SIZE, interpolation=cv2.INTER_LINEAR)
        tensor = rgb.transpose(2, 0, 1)[None].astype(np.float32) / 255
        mask = self._model.run(None, {self._input: tensor})[0][0, 0]

        # Steady where little changes, immediate where a person really moves.
        if self._mask is not None:
            change = np.abs(mask - self._mask)
            mask = self._mask + (mask - self._mask) * np.clip(0.25 + change * 1.5, 0, 1)
        self._mask = mask

        mask = cv2.resize(mask, size, interpolation=cv2.INTER_LINEAR)
        self._refined = protect_subject(mask, small_y, small_uv, self._face, motion)
        return self._refined


def protect_subject(mask, y, uv, face, motion):
    """Favor uncertain limbs and fine edges over aggressive background removal."""
    # Fill thin gaps around clothing, then preserve weak foreground predictions.
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    mask = np.clip((mask - 0.09) / 0.46, 0, 1)
    near = cv2.dilate(np.minimum(1, mask * 1.7), np.ones((11, 11), np.uint8))
    if motion is not None:
        # Widen the safety margin around moving silhouettes without treating
        # motion across the whole frame (e.g. a pan) as a person.
        movement = cv2.blur(motion, (3, 3)).astype(np.float32) / 32
        mask = np.maximum(mask, near * np.minimum(1, movement))
    if face is not None:
        # Match the current face's chroma locally to recover fingers and arms.
        # Ignore near-gray readings and limit the search to the body vicinity.
        x, v = round(face[0] * uv.shape[1]), round(face[1] * uv.shape[0])
        u, r = cv2.mean(uv[max(0, v - 3) : v + 4, max(0, x - 3) : x + 4])[:2]
        if abs(u - 128) + abs(r - 128) > 10:
            similar = cv2.inRange(uv, (u - 11, r - 12), (u + 11, r + 12))
            similar = cv2.resize(similar, WORK_SIZE).astype(np.float32) / 255
            # In front of a wall or wood of the same color, it says nothing about the person.
            if similar[near < 0.1].sum() < SKIN_ELSEWHERE * similar.size:
                reach = cv2.dilate(near, np.ones((23, 23), np.uint8))
                mask = np.maximum(mask, similar * reach)
    mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
    guide = y.astype(np.float32) / 255
    refined = _guided_filter(guide, mask, radius=4, epsilon=8e-4)
    # Keep the confident core sharp and feather the outer boundary.
    return np.clip(np.maximum(refined, mask * 0.88) * 1.1, 0, 1).astype(np.float32)


def _guided_filter(guide, source, radius, epsilon):
    size = (2 * radius + 1, 2 * radius + 1)
    mean_guide = cv2.blur(guide, size)
    mean_source = cv2.blur(source, size)
    variance = cv2.blur(guide * guide, size) - mean_guide * mean_guide
    covariance = cv2.blur(guide * source, size) - mean_guide * mean_source
    slope = covariance / (variance + epsilon)
    offset = mean_source - slope * mean_guide
    return cv2.blur(slope, size) * guide + cv2.blur(offset, size)


def _blend(front, back, mask):
    height, width = front.shape[:2]
    weight = cv2.resize(mask, (width, height), interpolation=cv2.INTER_LINEAR)
    return cv2.blendLinear(front, back, weight, 1 - weight)


def portrait(y, uv, mask, strength):
    sigma = 0.7 + 8 * strength
    # Leave the person out of the blur, or their colours bleed into the background around them.
    background = np.maximum(1 - mask, 1e-3)
    # A gradual falloff near the silhouette softens the cutout edge.
    falloff = cv2.GaussianBlur(mask, (0, 0), 3)
    keep = np.maximum(mask, falloff * 0.6)
    if strength < 0.15:
        keep = 1 - (1 - keep) * (strength / 0.15)
    total = cv2.GaussianBlur(background, (0, 0), sigma)

    def blurred(plane):
        height, width = plane.shape[:2]
        small = cv2.resize(plane, (mask.shape[1], mask.shape[0]), interpolation=cv2.INTER_AREA)
        planes = [
            cv2.GaussianBlur(channel.astype(np.float32) * background, (0, 0), sigma) / total
            for channel in cv2.split(small)
        ]
        small = cv2.merge(planes) if len(planes) > 1 else planes[0]
        return cv2.resize(
            np.clip(small + 0.5, 0, 255).astype(np.uint8), (width, height), interpolation=cv2.INTER_LINEAR
        )

    return _blend(y, blurred(y), keep), _blend(uv, blurred(uv), keep)


def studio_light(y, mask, strength, gain, face):
    """Lifts the person's midtones, keeping black and white in place, and dims the rest."""
    # Limited-range luma: 16 is black, 235 is white.
    level = np.clip((np.arange(256) - 16) / 219, 0, 1)
    lit = level ** (1 - 0.45 * strength * gain)
    dimmed = level * (1 - 0.72 * strength * (1 - level))

    def table(curve):
        return np.clip(curve * 219 + 16.5, 0, 255).astype(np.uint8)

    # Pull the edge inwards first: any lit background shows as a halo around the person.
    soft = cv2.GaussianBlur(cv2.erode(mask, np.ones((5, 5), np.uint8)), (0, 0), 1.5)
    if face is not None:
        # Concentrate the lift on the face, retaining some fill on clothing.
        h, w = mask.shape
        rows, cols = np.ogrid[:h, :w]
        distance = ((cols / w - face[0]) / 0.19) ** 2 + ((rows / h - face[1]) / 0.32) ** 2
        soft *= (0.62 + 0.38 * np.exp(-distance)).astype(np.float32)
    return _blend(cv2.LUT(y, table(lit)), cv2.LUT(y, table(dimmed)), soft)
