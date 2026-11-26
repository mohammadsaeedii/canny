import json
import os
from pathlib import Path
import cv2
import numpy as np
from .models import CalibrationInput

class Calibration:
    def __init__(self, path: str):
        self.path = Path(path)
        self.data: CalibrationInput | None = None
        self.matrix: np.ndarray | None = None
        if self.path.exists():
            self.set(CalibrationInput.model_validate_json(self.path.read_text()), persist=False)

    def set(self, data: CalibrationInput, persist: bool = True):
        src = np.array([[p.x, p.y] for p in data.image_points], dtype=np.float64)
        dst = np.array([[p.x, p.y] for p in data.workspace_points], dtype=np.float64)
        matrix, _ = cv2.findHomography(src, dst, 0)
        if matrix is None or not np.isfinite(matrix).all() or abs(np.linalg.det(matrix)) < 1e-12:
            raise ValueError('Reference points do not define a valid homography')
        projected = cv2.perspectiveTransform(src.reshape(-1, 1, 2), matrix).reshape(-1, 2)
        if not np.isfinite(projected).all() or np.max(np.linalg.norm(projected - dst, axis=1)) > 5:
            raise ValueError('Reference points are inconsistent (maximum error exceeds 5 mm)')
        if persist:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(data.model_dump_json(indent=2))
            os.replace(tmp, self.path)
        self.data, self.matrix = data, matrix

    def reset(self):
        self.path.unlink(missing_ok=True)
        self.data = self.matrix = None

    def map(self, x: float, y: float):
        if self.matrix is None:
            return None
        result = self.matrix @ np.array([x, y, 1.0])
        if abs(result[2]) < 1e-12:
            return None
        result = result[:2] / result[2]
        if not np.isfinite(result).all():
            return None
        return {'x': float(result[0]), 'y': float(result[1])}
