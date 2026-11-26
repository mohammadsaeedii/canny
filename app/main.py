import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from urllib.parse import urlparse
import cv2
import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from .calibration import Calibration
from .models import CalibrationInput, Config, CameraConfig
from .vision import decode, process
from .stream import FrameParser

logging.basicConfig(level=os.getenv('LOG_LEVEL', 'INFO'), format='%(message)s')
logger = logging.getLogger('robot_vision')
MAX_BYTES = int(os.getenv('MAX_IMAGE_BYTES', '5000000'))
calibration = Calibration(os.getenv('CALIBRATION_PATH', 'data/calibration/calibration.json'))
config = Config()
uncalibrated = Calibration(os.devnull + '.robot-vision-no-calibration')
camera_source = os.getenv('CAMERA_SOURCE', 'http://10.99.144.124:81/stream')
latest = None
images = {}
app = FastAPI(title='Robot Vision', version='1.0.0')
static_dir = Path(__file__).parent / 'static'
app.mount('/static', StaticFiles(directory=static_dir), name='static')

@app.get('/', include_in_schema=False)
def dashboard():
    return FileResponse(static_dir / 'index.html')

def check_resolution(cfg: Config):
    if calibration.data and (cfg.width, cfg.height) != (calibration.data.image_width, calibration.data.image_height):
        raise HTTPException(409, 'Processing resolution differs from calibration; reset or recalibrate')

async def read_upload(file: UploadFile):
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, 'Image exceeds upload limit')
    return data

def run_detection(data: bytes, apply_calibration: bool = True):
    global latest, images
    start = time.perf_counter()
    cfg = config.model_copy()
    if apply_calibration:
        check_resolution(cfg)
    active_calibration = calibration if apply_calibration else uncalibrated
    try:
        image = decode(data)
        objects, stages = process(image, cfg, active_calibration)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    encoded = {}
    for name, stage in stages.items():
        ok, buffer = cv2.imencode('.jpg' if name != 'edges' else '.png', stage)
        if not ok:
            raise HTTPException(500, 'Could not encode image')
        encoded[name] = buffer.tobytes()
    detection = {'detection_id': str(uuid.uuid4()), 'object_count': len(objects), 'objects': objects, 'processing_duration_ms': round((time.perf_counter()-start)*1000, 2), 'calibrated': active_calibration.data is not None, 'workspace_coordinates_available': active_calibration.data is not None, 'image_size': {'width': cfg.width, 'height': cfg.height}}
    images, latest = encoded, detection
    logger.info('detection_id=%s objects=%s duration_ms=%s', detection['detection_id'], len(objects), detection['processing_duration_ms'])
    return detection

@app.get('/health')
def health():
    return {'status': 'ok', 'version': app.version}

@app.post('/api/v1/detection/image')
async def detect_image(file: UploadFile = File(...), apply_calibration: bool = True):
    return await run_in_threadpool(run_detection, await read_upload(file), apply_calibration)

@app.post('/api/v1/detection/capture')
async def capture():
    url = camera_source
    if urlparse(url).path.rstrip('/').endswith('/stream'):
        raise HTTPException(400, 'برای منبع stream از دکمه نمایش زنده استفاده کنید')
    if urlparse(url).scheme not in ('http', 'https') or not urlparse(url).hostname:
        raise HTTPException(503, 'CAMERA_SOURCE is not configured as an HTTP URL')
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as client:
            async with client.stream('GET', url) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise HTTPException(413, 'Camera image exceeds limit')
    except httpx.HTTPError as exc:
        logger.warning('camera_error=%r', exc)
        raise HTTPException(502, 'Camera capture failed') from exc
    return await run_in_threadpool(run_detection, bytes(data))

@app.get('/api/v1/detection/stream')
async def detection_stream(stage: str = 'result'):
    if stage not in ('result', 'original', 'grayscale', 'blurred', 'edges'):
        raise HTTPException(400, 'Invalid image stage')
    url = camera_source
    if urlparse(url).scheme not in ('http', 'https') or not urlparse(url).hostname:
        raise HTTPException(503, 'CAMERA_SOURCE is not configured as an HTTP URL')
    client = httpx.AsyncClient(timeout=httpx.Timeout(10), follow_redirects=False, trust_env=False)
    try:
        response = await client.send(client.build_request('GET', url), stream=True)
        response.raise_for_status()
        if not response.headers.get('content-type', '').lower().startswith('multipart/'):
            await response.aclose()
            raise HTTPException(502, 'Camera did not return an MJPEG stream')
    except httpx.HTTPError as exc:
        await client.aclose()
        logger.warning('camera_stream_error=%r', exc)
        raise HTTPException(502, 'Camera stream connection failed') from exc
    except Exception:
        await client.aclose()
        raise

    async def generate():
        parser = FrameParser(MAX_BYTES)
        try:
            async for chunk in response.aiter_bytes():
                for frame in parser.feed(chunk):
                    await run_in_threadpool(run_detection, frame)
                    output = images[stage]
                    mime = 'image/png' if stage == 'edges' else 'image/jpeg'
                    yield b'--frame\r\nContent-Type: ' + mime.encode() + b'\r\nContent-Length: ' + str(len(output)).encode() + b'\r\n\r\n' + output + b'\r\n'
        except (httpx.HTTPError, ValueError, HTTPException) as exc:
            logger.warning('camera_stream_interrupted=%r', exc)
        finally:
            await response.aclose()
            await client.aclose()
    return StreamingResponse(generate(), media_type='multipart/x-mixed-replace; boundary=frame', headers={'Cache-Control': 'no-store'})

@app.post('/api/v1/processing/edges')
async def edges(file: UploadFile = File(...)):
    data = await read_upload(file)
    def render():
        try:
            image = decode(data)
            _, stages = process(image, config.model_copy(), Calibration(os.devnull + '.nonexistent'))
            ok, encoded = cv2.imencode('.png', stages['edges'])
            if not ok:
                raise HTTPException(500, 'Could not encode edge map')
            return encoded.tobytes()
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return Response(await run_in_threadpool(render), media_type='image/png')

@app.get('/api/v1/detection/latest')
def get_latest():
    if latest is None:
        raise HTTPException(404, 'No detection yet')
    return latest

@app.get('/api/v1/detection/latest/images/{stage}')
def get_image(stage: str):
    if stage not in images:
        raise HTTPException(404, 'Image stage not found')
    return Response(images[stage], media_type='image/png' if stage == 'edges' else 'image/jpeg')

@app.get('/api/v1/camera')
def get_camera():
    return {'source': camera_source}

@app.put('/api/v1/camera')
def set_camera(value: CameraConfig):
    global camera_source
    camera_source = value.source.strip()
    return {'source': camera_source}

@app.get('/api/v1/config')
def get_config():
    return config

@app.put('/api/v1/config')
def set_config(value: Config):
    global config
    check_resolution(value)
    config = value
    return config

@app.get('/api/v1/calibration')
def get_calibration():
    return {'calibrated': calibration.data is not None, 'settings': calibration.data}

@app.post('/api/v1/calibration')
def set_calibration(value: CalibrationInput):
    global latest, images
    if (value.image_width, value.image_height) != (config.width, config.height):
        raise HTTPException(422, 'Calibration image dimensions must match processing resolution')
    try:
        calibration.set(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    latest, images = None, {}
    return get_calibration()

@app.delete('/api/v1/calibration')
def reset_calibration():
    global latest, images
    calibration.reset()
    latest, images = None, {}
    return get_calibration()
