from pydantic import BaseModel, Field, model_validator

class Point(BaseModel):
    x: float
    y: float

class Config(BaseModel):
    width: int = Field(default=640, ge=64, le=1920)
    height: int = Field(default=480, ge=64, le=1080)
    blur_kernel: int = Field(default=5, ge=1, le=31)
    canny_low: int = Field(default=50, ge=0, le=255)
    canny_high: int = Field(default=150, ge=0, le=255)
    aperture: int = 3
    min_area: float = Field(default=200, ge=0)
    max_area: float = Field(default=1000000, gt=0)
    threshold: int | None = Field(default=None, ge=0, le=255)
    approximation: float = Field(default=0.02, ge=0, le=0.2)

    @model_validator(mode='after')
    def valid(self):
        if self.blur_kernel % 2 != 1 or self.aperture not in (3, 5, 7) or self.canny_low >= self.canny_high or self.min_area >= self.max_area:
            raise ValueError('Invalid kernel, aperture, threshold or area range')
        return self

class CalibrationInput(BaseModel):
    image_points: list[Point] = Field(min_length=4)
    workspace_points: list[Point] = Field(min_length=4)
    workspace_width_mm: float = Field(gt=0, le=100000)
    workspace_height_mm: float = Field(gt=0, le=100000)
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)

    @model_validator(mode='after')
    def valid(self):
        if len(self.image_points) != len(self.workspace_points):
            raise ValueError('Point lists must have equal length')
        if any(not (0 <= p.x <= self.workspace_width_mm and 0 <= p.y <= self.workspace_height_mm) for p in self.workspace_points):
            raise ValueError('Reference points must lie within workspace')
        if any(not (0 <= p.x < self.image_width and 0 <= p.y < self.image_height) for p in self.image_points):
            raise ValueError('Image reference points must lie within the image')
        return self

class CameraConfig(BaseModel):
    source: str = Field(max_length=2048)

    @model_validator(mode='after')
    def valid(self):
        from urllib.parse import urlsplit
        try:
            url = urlsplit(self.source.strip())
            if url.scheme not in ('http', 'https') or not url.hostname or url.username is not None or url.password is not None:
                raise ValueError('آدرس دوربین باید یک URL معتبر HTTP یا HTTPS بدون نام کاربری و رمز باشد')
            _ = url.port
        except ValueError as exc:
            raise ValueError('آدرس دوربین معتبر نیست؛ نمونه: http://192.168.1.50/capture') from exc
        return self
