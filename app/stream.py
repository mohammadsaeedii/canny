"""Extract bounded JPEG frames from an MJPEG byte stream."""

class FrameParser:
    def __init__(self, max_bytes: int):
        self.buffer = bytearray()
        self.max_bytes = max_bytes

    def feed(self, chunk: bytes) -> list[bytes]:
        self.buffer.extend(chunk)
        frames = []
        while True:
            start = self.buffer.find(b'\xff\xd8')
            if start < 0:
                # Preserve a possible first byte of the JPEG marker.
                self.buffer = self.buffer[-1:]
                break
            if start:
                del self.buffer[:start]
            end = self.buffer.find(b'\xff\xd9', 2)
            if end < 0:
                if len(self.buffer) > self.max_bytes:
                    raise ValueError('Camera frame exceeds image limit')
                break
            if end + 2 > self.max_bytes:
                raise ValueError('Camera frame exceeds image limit')
            frames.append(bytes(self.buffer[:end + 2]))
            del self.buffer[:end + 2]
        return frames
