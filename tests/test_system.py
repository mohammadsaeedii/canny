import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from app.calibration import Calibration
from app.models import CalibrationInput, Config
from app.robotics import MockController, build_command
from app.vision import process
from app.main import app

@pytest.fixture
def cal(tmp_path):
    c = Calibration(str(tmp_path/'cal.json'))
    c.set(CalibrationInput(image_points=[{'x':0,'y':0},{'x':639,'y':0},{'x':639,'y':479},{'x':0,'y':479}], workspace_points=[{'x':0,'y':0},{'x':300,'y':0},{'x':300,'y':200},{'x':0,'y':200}], workspace_width_mm=300, workspace_height_mm=200, image_width=640, image_height=480))
    return c

def sample():
    im = np.zeros((480,640,3), np.uint8)
    cv2.rectangle(im, (50,60), (150,140), (255,255,255), -1)
    cv2.circle(im, (300,200), 35, (255,255,255), -1)
    return im

def test_pipeline(tmp_path):
    objects, stages = process(sample(), Config(), Calibration(str(tmp_path/'none')))
    assert len(objects) == 2
    obj = objects[0]
    assert obj['pixel_coordinates']['x'] == pytest.approx(100, abs=2)
    assert obj['pixel_coordinates']['y'] == pytest.approx(100, abs=2)
    assert obj['bounding_box']['width'] == pytest.approx(100, abs=3)
    assert min(obj['orientation_degrees'], 180-obj['orientation_degrees']) < 2
    assert np.count_nonzero(stages['edges']) > 0
    assert obj['workspace_coordinates'] is None

def test_calibration_persistence(cal):
    assert cal.map(319.5, 239.5)['x'] == pytest.approx(150)
    loaded = Calibration(str(cal.path))
    assert loaded.map(319.5,239.5)['y'] == pytest.approx(100)
    loaded.reset()
    assert not cal.path.exists()

def test_controller_safety(cal):
    obj = {'id':1, 'pixel_coordinates':{'x':100,'y':100}, 'orientation_degrees':0}
    command = build_command(obj, cal)
    mock = MockController()
    mock.send(obj, cal)
    assert mock.commands == [command]
    obj['pixel_coordinates']['x'] = 1000
    with pytest.raises(ValueError): build_command(obj, cal)
    cal.reset()
    with pytest.raises(ValueError): build_command(obj, cal)

def test_api():
    client = TestClient(app)
    assert client.get('/health').status_code == 200
    assert client.post('/api/v1/detection/image', files={'file':('bad.jpg', b'bad', 'image/jpeg')}).status_code == 400
    assert client.put('/api/v1/config', json={'blur_kernel':4}).status_code == 422
    ok, encoded = cv2.imencode('.jpg', sample())
    response = client.post('/api/v1/detection/image', files={'file':('test.jpg', encoded.tobytes(), 'image/jpeg')})
    assert response.status_code == 200
    assert response.json()['object_count'] == 2
    assert client.get('/api/v1/detection/latest/images/result').status_code == 200
    assert client.post('/api/v1/processing/edges', files={'file':('test.jpg', encoded.tobytes(), 'image/jpeg')}).headers['content-type'] == 'image/png'

def test_mjpeg_frame_parser():
    from app.stream import FrameParser
    parser = FrameParser(20)
    assert parser.feed(b'--frame\r\n\xff') == []
    assert parser.feed(b'\xd8abc\xff\xd9--frame\xff\xd8def') == [b'\xff\xd8abc\xff\xd9']
    assert parser.feed(b'\xff\xd9') == [b'\xff\xd8def\xff\xd9']
    with pytest.raises(ValueError):
        parser.feed(b'\xff\xd8' + b'x' * 21)

def test_stream_from_synthetic_camera(monkeypatch):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread
    from app import main
    jpeg = cv2.imencode('.jpg', sample())[1].tobytes()
    class Camera(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
            self.end_headers()
            self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + jpeg + b'\r\n--frame--\r\n')
        def log_message(self, *args):
            pass
    server = HTTPServer(('127.0.0.1', 0), Camera)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    monkeypatch.setattr(main, 'camera_source', f'http://127.0.0.1:{server.server_port}/stream')
    try:
        response = TestClient(app).get('/api/v1/detection/stream')
        assert response.status_code == 200
        assert response.content.startswith(b'--frame\r\nContent-Type: image/jpeg')
        assert main.latest['object_count'] == 2
    finally:
        server.shutdown()
        worker.join()
        server.server_close()

def test_webcam_can_disable_workspace_mapping(cal, monkeypatch):
    from app import main
    monkeypatch.setattr(main, 'calibration', cal)
    encoded = cv2.imencode('.jpg', sample())[1].tobytes()
    response = TestClient(app).post('/api/v1/detection/image?apply_calibration=false', files={'file': ('webcam.jpg', encoded, 'image/jpeg')})
    assert response.status_code == 200
    assert not response.json()['calibrated']
    assert all(obj['workspace_coordinates'] is None for obj in response.json()['objects'])
