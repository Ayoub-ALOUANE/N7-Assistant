"""OpenCV preprocessing pipeline for uploaded document images.

Conventions:
- ``load_image`` and OpenCV operations use BGR arrays (``uint8``).
- ``preprocess_image`` returns a :class:`PreprocessResult` whose ``image`` is
  RGB ``uint8`` (ready for Pillow / torchvision / OCR).
- ``skew_angle`` is the angle (degrees) applied to correct the input image.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

DEFAULT_MAX_SIDE = 1600


@dataclass
class PreprocessResult:
    image: np.ndarray  # RGB, uint8
    original_size: tuple[int, int]  # (width, height)
    processed_size: tuple[int, int]  # (width, height)
    skew_angle: float
    color_order: str = "RGB"
    # Resize factors: processed_size / original_size (1.0 when no resizing).
    scale_x: float | None = None
    scale_y: float | None = None

    def _inverse_rotation_matrix(self) -> np.ndarray | None:
        if abs(self.skew_angle) < 1e-6:
            return None
        width, height = self.processed_size
        center = (width / 2.0, height / 2.0)
        forward = cv2.getRotationMatrix2D(center, self.skew_angle, 1.0)
        return cv2.invertAffineTransform(forward)

    def map_point_to_original(self, x: float, y: float) -> tuple[float, float]:
        """Map a point from the processed (deskewed) image back to the original image."""
        inverse = self._inverse_rotation_matrix()
        if inverse is not None:
            x_resized = inverse[0, 0] * x + inverse[0, 1] * y + inverse[0, 2]
            y_resized = inverse[1, 0] * x + inverse[1, 1] * y + inverse[1, 2]
        else:
            x_resized, y_resized = float(x), float(y)
        scale_x = (
            self.scale_x
            if self.scale_x is not None
            else self.processed_size[0] / self.original_size[0]
        )
        scale_y = (
            self.scale_y
            if self.scale_y is not None
            else self.processed_size[1] / self.original_size[1]
        )
        original_x = min(max(x_resized / scale_x, 0.0), float(self.original_size[0]))
        original_y = min(max(y_resized / scale_y, 0.0), float(self.original_size[1]))
        return original_x, original_y

    def map_polygon_to_original(self, polygon: list[list[float]] | np.ndarray) -> list[list[float]]:
        """Map a polygon's points back to original image coordinates."""
        mapped: list[list[float]] = []
        for point in polygon:
            if len(point) < 2:
                continue
            x_original, y_original = self.map_point_to_original(float(point[0]), float(point[1]))
            mapped.append([round(x_original, 2), round(y_original, 2)])
        return mapped

    def map_bbox_to_original(self, bbox: tuple[float, float, float, float] | list[float]) -> tuple[int, int, int, int]:
        """Map an axis-aligned box back to original coordinates."""
        x1, y1, x2, y2 = (float(value) for value in bbox)
        corners = [
            self.map_point_to_original(x1, y1),
            self.map_point_to_original(x2, y1),
            self.map_point_to_original(x2, y2),
            self.map_point_to_original(x1, y2),
        ]
        xs = [point[0] for point in corners]
        ys = [point[1] for point in corners]
        width, height = self.original_size
        return (
            int(round(min(max(min(xs), 0.0), width))),
            int(round(min(max(min(ys), 0.0), height))),
            int(round(min(max(max(xs), 0.0), width))),
            int(round(min(max(max(ys), 0.0), height))),
        )


def load_image(source: str | Path | bytes) -> np.ndarray:
    """Read an image as BGR, including paths with non-ASCII characters."""
    if isinstance(source, (bytes, bytearray)):
        buffer = np.frombuffer(source, dtype=np.uint8)
        image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    else:
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(f"Image not found: {path}")
        buffer = np.fromfile(str(path), dtype=np.uint8)
        image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        raise ValueError("Unreadable or empty image.")
    return image


def ensure_bgr(image: np.ndarray) -> np.ndarray:
    """Normalize grayscale/BGRA input to a 3-channel BGR uint8 image."""
    if not isinstance(image, np.ndarray) or image.size == 0:
        raise ValueError("Image must be a non-empty numpy array.")
    if image.dtype != np.uint8:
        image = cv2.normalize(image, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.ndim == 3 and image.shape[2] == 1:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.ndim == 3 and image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    if image.ndim == 3 and image.shape[2] == 3:
        return image
    raise ValueError(f"Unsupported image shape: {image.shape}")


def bgr_to_rgb(image: np.ndarray) -> np.ndarray:
    bgr = ensure_bgr(image)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def to_grayscale(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return image
    bgr = ensure_bgr(image)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)


def resize_image(
    image: np.ndarray,
    max_side: int = DEFAULT_MAX_SIDE,
) -> np.ndarray:
    """Resize an image proportionally so its longest side does not exceed max_side."""
    if max_side <= 0:
        raise ValueError("max_side must be positive.")
    height, width = image.shape[:2]
    longest = max(height, width)
    if longest <= max_side:
        return image.copy()
    scale = max_side / float(longest)
    new_width = max(1, int(round(width * scale)))
    new_height = max(1, int(round(height * scale)))
    return cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA)


def denoise_image(image: np.ndarray, sigma_color: float = 35.0, sigma_space: float = 35.0) -> np.ndarray:
    """Edge-preserving denoising (bilateral filter) working on BGR or grayscale."""
    return cv2.bilateralFilter(image, d=5, sigmaColor=sigma_color, sigmaSpace=sigma_space)


def enhance_contrast(
    image: np.ndarray,
    clip_limit: float = 2.0,
    tile_grid_size: tuple[int, int] = (8, 8),
) -> np.ndarray:
    """Apply CLAHE to the luminance channel while preserving colors."""
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=tile_grid_size)
    if image.ndim == 2:
        return clahe.apply(image)
    bgr = ensure_bgr(image)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    lightness, channel_a, channel_b = cv2.split(lab)
    lightness = clahe.apply(lightness)
    merged = cv2.merge((lightness, channel_a, channel_b))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def rotate_image(image: np.ndarray, angle: float) -> np.ndarray:
    """Rotate around the center and fill the border with white."""
    if abs(angle) < 1e-6:
        return image.copy()
    height, width = image.shape[:2]
    center = (width / 2.0, height / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    border_value = 255 if image.ndim == 2 else (255, 255, 255)
    return cv2.warpAffine(
        image,
        matrix,
        (width, height),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border_value,
    )


def estimate_skew_angle(
    image: np.ndarray,
    max_angle: float = 10.0,
    angle_step: float = 0.5,
    working_side: int = 700,
) -> float:
    """Estimate the rotation angle that maximizes horizontal projection variance.

    The returned angle follows the OpenCV convention and can be passed directly
    to :func:`rotate_image`.
    """
    if image.ndim == 3:
        gray = cv2.cvtColor(ensure_bgr(image), cv2.COLOR_BGR2GRAY)
    else:
        gray = image
    small = resize_image(gray, working_side)
    _, binary = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    height, width = binary.shape[:2]
    center = (width / 2.0, height / 2.0)

    best_angle = 0.0
    best_score = -1.0
    steps = int(round(max_angle / angle_step))
    for index in range(-steps, steps + 1):
        angle = index * angle_step
        matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(
            binary,
            matrix,
            (width, height),
            flags=cv2.INTER_NEAREST,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        projection = rotated.sum(axis=1, dtype=np.float64)
        score = float(np.var(projection))
        if score > best_score:
            best_score = score
            best_angle = angle

    if abs(best_angle) < angle_step / 2:
        return 0.0
    return float(best_angle)


def preprocess_image(
    image: np.ndarray,
    *,
    max_side: int = DEFAULT_MAX_SIDE,
    denoise: bool = True,
    deskew: bool = True,
    enhance: bool = True,
    max_skew_angle: float = 10.0,
) -> PreprocessResult:
    """Run the full OpenCV preprocessing chain and return an RGB image."""
    bgr = ensure_bgr(image)
    original_height, original_width = bgr.shape[:2]
    processed = resize_image(bgr, max_side=max_side)

    if denoise:
        processed = denoise_image(processed)

    skew_angle = 0.0
    if deskew:
        skew_angle = estimate_skew_angle(processed, max_angle=max_skew_angle)
        if skew_angle != 0.0:
            processed = rotate_image(processed, skew_angle)

    if enhance:
        processed = enhance_contrast(processed)

    processed_height, processed_width = processed.shape[:2]
    return PreprocessResult(
        image=cv2.cvtColor(processed, cv2.COLOR_BGR2RGB),
        original_size=(original_width, original_height),
        processed_size=(processed_width, processed_height),
        skew_angle=round(skew_angle, 2),
        color_order="RGB",
        scale_x=processed_width / float(original_width),
        scale_y=processed_height / float(original_height),
    )


def preprocess_path(source: str | Path | bytes, **kwargs) -> PreprocessResult:
    """Load and preprocess an image file or bytes payload."""
    return preprocess_image(load_image(source), **kwargs)
