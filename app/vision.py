import cv2
import numpy as np
from .models import Config
from .calibration import Calibration

def decode(data: bytes):
    if len(data) < 4 or not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise ValueError('A complete JPEG image is required')
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError('Invalid JPEG image')
    return image

def process(image: np.ndarray, config: Config, calibration: Calibration):
    original = cv2.resize(image, (config.width, config.height), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(original, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (config.blur_kernel, config.blur_kernel), 0)
    source = blurred if config.threshold is None else cv2.threshold(blurred, config.threshold, 255, cv2.THRESH_BINARY)[1]
    edges = cv2.Canny(source, config.canny_low, config.canny_high, apertureSize=config.aperture)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    result = original.copy()
    objects = []
    for contour in sorted(contours, key=lambda c: cv2.boundingRect(c)[:2]):
        area = cv2.contourArea(contour)
        if not config.min_area <= area <= config.max_area:
            continue
        moments = cv2.moments(contour)
        if abs(moments['m00']) < 1e-12:
            continue
        cx, cy = moments['m10']/moments['m00'], moments['m01']/moments['m00']
        x, y, w, h = cv2.boundingRect(contour)
        rect = cv2.minAreaRect(contour)
        (rx, ry), (rw, rh), angle = rect
        angle = (angle + (90 if rw < rh else 0)) % 180
        polygon = cv2.approxPolyDP(contour, config.approximation * cv2.arcLength(contour, True), True)
        obj = {'id': len(objects)+1, 'bounding_box': {'x': x, 'y': y, 'width': w, 'height': h}, 'pixel_coordinates': {'x': cx, 'y': cy}, 'workspace_coordinates': calibration.map(cx, cy), 'area': area, 'perimeter': cv2.arcLength(contour, True), 'orientation_degrees': float(angle), 'rotated_rectangle': {'center': {'x': rx, 'y': ry}, 'width': rw, 'height': rh, 'angle': float(rect[2])}, 'polygon': [{'x': int(p[0][0]), 'y': int(p[0][1])} for p in polygon]}
        objects.append(obj)
        cv2.drawContours(result, [contour], -1, (0, 255, 0), 2)
        cv2.rectangle(result, (x, y), (x+w, y+h), (255, 0, 0), 1)
        center = (round(cx), round(cy))
        cv2.circle(result, center, 3, (0, 0, 255), -1)
        rad = np.deg2rad(angle)
        cv2.line(result, center, (round(cx+30*np.cos(rad)), round(cy+30*np.sin(rad))), (0, 0, 255), 2)
        cv2.putText(result, f"{obj['id']}: ({cx:.0f}, {cy:.0f})", (x, max(12, y-5)), cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 255, 255), 1)
    return objects, {'original': original, 'grayscale': gray, 'blurred': blurred, 'edges': edges, 'result': result}
