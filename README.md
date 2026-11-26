# Robot Vision

A classical OpenCV vision backend for an ESP32-CAM and a future robotic arm. It detects contours, estimates image geometry, and maps centers onto a calibrated planar workspace. No motor movement is performed automatically. Python 3.11+ is required.

## Architecture and limitations

FastAPI handles uploads and camera snapshots; CPU processing runs in a worker thread. `vision.py` implements resize, grayscale, blur, optional threshold, Canny, external contours, moments, polygon and rotated rectangle measurements. `calibration.py` stores a homography and `robotics.py` provides command generation and mock, HTTP and serial adapters. Detection results and processing configuration are in memory; calibration persists in JSON. Object IDs only identify objects within a single detection. The latest images and result are process-local; use a single worker.

The camera must be fixed above a flat workspace. Homography applies to the calibration plane: raised objects, lens distortion, vibration, occlusion, shadows and glare introduce error. OV2640 exposure, JPEG artifacts, Wi-Fi reliability and limited resolution affect detection. Choose a resolution and lighting that resolve the objects, verify real-world errors across the workspace, and recalibrate after moving the camera. The orientation is the long axis in **image coordinates**, modulo 180 degrees, not a calibrated robot orientation; symmetric objects have ambiguous orientation. Area and perimeter are in pixels. The system does not do inverse kinematics, collision avoidance, grasp planning, or hardware control safety.

## Setup

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Export the variables in .env in your shell, or set them individually:
set -a; source .env; set +a
uvicorn app.main:app --host "$HOST" --port "$PORT"
```

Alternatively run `docker compose up --build` after setting `CAMERA_SOURCE` in the environment or `.env`. API documentation: `http://10.99.144.124:8000/docs`. The address must actually belong to the computer running the server; bind to `0.0.0.0`, connect both devices to the same network, and permit TCP port 8000 through its firewall. `CAMERA_SOURCE` is the camera's separate address, for example `http://10.99.144.50/capture`. Configure the ESP32-CAM firmware to connect to Wi-Fi and expose a JPEG snapshot at that URL; endpoint paths depend on the firmware. Alternatively it may POST a multipart field named `file` to the server. This project does not include camera firmware.

The API has no authentication or TLS; restrict it to a trusted network. The camera URL is administrator-controlled. Uploads default to 5 MB (`MAX_IMAGE_BYTES`). The service does not load `.env` automatically outside Docker Compose. Calibration path is configurable via `CALIBRATION_PATH`.

## API examples

```sh
BASE=http://10.99.144.124:8000
curl "$BASE/health"
curl -F file=@sample.jpg "$BASE/api/v1/detection/image"
curl -X POST "$BASE/api/v1/detection/capture"
curl -F file=@sample.jpg "$BASE/api/v1/processing/edges" -o edges.png
curl "$BASE/api/v1/detection/latest"
curl "$BASE/api/v1/detection/latest/images/result" -o result.jpg
curl "$BASE/api/v1/detection/latest/images/original" -o original.jpg
curl "$BASE/api/v1/detection/latest/images/grayscale" -o gray.jpg
curl "$BASE/api/v1/detection/latest/images/blurred" -o blurred.jpg
curl "$BASE/api/v1/detection/latest/images/edges" -o edges.png
curl "$BASE/api/v1/config"
curl -X PUT "$BASE/api/v1/config" -H 'Content-Type: application/json' -d '{"width":640,"height":480,"canny_low":40,"canny_high":120,"blur_kernel":5,"min_area":200}'
curl "$BASE/api/v1/calibration"
curl -X DELETE "$BASE/api/v1/calibration"
```

A detection response has the shape `{"detection_id":"...","object_count":1,"objects":[{"id":1,"pixel_coordinates":{"x":100.0,"y":100.0},"workspace_coordinates":null, ...}],"processing_duration_ms":12.3,"calibrated":false,"workspace_coordinates_available":false,"image_size":{"width":640,"height":480}}`. Values are illustrative, not measurements. Configure processing with PUT; omitted fields use defaults. Changes are not persisted.

## Calibration

Place at least four non-collinear, accurately measured reference points on the workspace plane. Capture an image, inspect the **resized original** stage, and record the matching pixel positions and workspace coordinates in millimeters in the same order. The origin and axes must match the future robot's coordinate frame. Configure workspace dimensions and processing resolution first. Example:

```sh
curl -X POST "$BASE/api/v1/calibration" -H 'Content-Type: application/json' -d '{"image_width":640,"image_height":480,"workspace_width_mm":300,"workspace_height_mm":200,"image_points":[{"x":50,"y":50},{"x":590,"y":50},{"x":590,"y":430},{"x":50,"y":430}],"workspace_points":[{"x":0,"y":0},{"x":300,"y":0},{"x":300,"y":200},{"x":0,"y":200}]}'
```

These numbers are illustrative only. Calibration checks the reference fit but cannot prove physical accuracy. Check independent points, especially near edges. Reset and recalibrate before changing resolution. A detection outside the workspace may still be reported, but command generation rejects it. Uncalibrated results have null workspace coordinates.

## Tests and future controller

Run `pytest -q`; synthetic rectangles and circles require no camera or arm. `app.robotics.build_command` validates a current calibration and workspace limits; the caller may explicitly call `send(object, calibration)` on `MockController`, `HTTPController(url)` or `SerialController(port, baudrate)`. Each adapter validates the coordinates immediately before dispatch. No API sends commands. Integrations must handle stale detections and verify the robot frame and orientation. Physical camera capture, accuracy, serial/HTTP controller communication, and all motor behavior require actual hardware testing.

## Live MJPEG stream

The dashboard can display and process an ESP32-CAM MJPEG stream. The default camera source is `http://10.99.144.124:81/stream`; override `CAMERA_SOURCE` or use the camera setting in the dashboard. Use **شروع نمایش زنده** for MJPEG URLs. For a single capture, configure a snapshot JPEG URL instead. Stream performance and detection accuracy depend on the camera, network and server; physical verification is still required.
