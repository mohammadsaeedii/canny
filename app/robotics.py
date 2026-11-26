import json
from urllib.request import Request, urlopen
from .calibration import Calibration

def build_command(obj: dict, calibration: Calibration):
    if calibration.data is None:
        raise ValueError('Calibration is required')
    point = calibration.map(obj['pixel_coordinates']['x'], obj['pixel_coordinates']['y'])
    if point is None or not (0 <= point['x'] <= calibration.data.workspace_width_mm and 0 <= point['y'] <= calibration.data.workspace_height_mm):
        raise ValueError('Coordinates outside workspace or unavailable')
    return {'command': 'PICK', 'object_id': obj['id'], 'x': point['x'], 'y': point['y'], 'z': None, 'angle': obj['orientation_degrees']}

class MockController:
    def __init__(self):
        self.commands = []
    def send(self, obj: dict, calibration: Calibration):
        command = build_command(obj, calibration)
        self.commands.append(command)
        return command

class HTTPController:
    def __init__(self, url: str):
        self.url = url
    def send(self, obj: dict, calibration: Calibration):
        command = build_command(obj, calibration)
        request = Request(self.url, json.dumps(command).encode(), {'Content-Type': 'application/json'}, method='POST')
        with urlopen(request, timeout=5) as response:
            return response.read()

class SerialController:
    def __init__(self, port: str, baudrate: int = 115200):
        self.port, self.baudrate = port, baudrate
    def send(self, obj: dict, calibration: Calibration):
        command = build_command(obj, calibration)
        import serial
        with serial.Serial(self.port, self.baudrate, timeout=5, write_timeout=5) as connection:
            connection.write((json.dumps(command) + '\n').encode())
