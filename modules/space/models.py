"""Form contracts compatible with common.js api()."""
from urllib.parse import unquote, urlsplit
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def resource_url(value: str) -> str:
    if not value:
        return value
    decoded = unquote(value)
    if any(ord(c) < 32 for c in decoded) or '\\' in decoded:
        raise ValueError('資源網址含不允許的字元')
    parts = urlsplit(value)
    if value.startswith('/space/assets/') and '..' not in decoded.split('/'):
        if not parts.netloc and not parts.scheme:
            return value
    if parts.scheme == 'https' and parts.hostname and not parts.username and not parts.password:
        return value
    raise ValueError('資源須為 HTTPS 圖片網址或 /space/assets/ 下的路徑')


class FormModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)


class Classroom(FormModel):
    code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    capacity: int | None = Field(default=None, gt=0, le=100000)
    space_type: str = Field(default='', max_length=80)
    is_bookable: bool = False
    booking_source: str = Field(default='', max_length=2000)
    floor_id: int | None = Field(default=None, gt=0)
    description: str = Field(default='', max_length=10000)
    equipment: str = Field(default='', max_length=5000)
    source: str = Field(default='', max_length=2000)
    is_demo: bool = False
    is_active: bool = True
    marker_x: float | None = Field(default=None, ge=0, le=100)
    marker_y: float | None = Field(default=None, ge=0, le=100)

    @field_validator('floor_id', 'capacity', 'marker_x', 'marker_y', mode='before')
    @classmethod
    def empty_to_none(cls, value):
        return None if value == '' else value

    @model_validator(mode='after')
    def valid_marker(self):
        if self.is_bookable and (not self.capacity or not self.booking_source or self.is_demo):
            raise ValueError('開放借用須確認容量及填寫核准依據，且不得使用測試空間')
        if (self.marker_x is None) != (self.marker_y is None):
            raise ValueError('X、Y 座標必須一起填寫或一起清空')
        if self.marker_x is not None and self.floor_id is None:
            raise ValueError('標記須指定樓層')
        return self


class Floor(FormModel):
    name: str = Field(min_length=1, max_length=80)
    sort_order: int = Field(default=0, ge=-1000, le=1000)
    plan_url: str = Field(default='', max_length=2000)
    source: str = Field(default='', max_length=2000)
    is_demo: bool = False
    _url = field_validator('plan_url')(resource_url)


class Media(FormModel):
    kind: str = Field(pattern=r'^(photo|panorama)$')
    url: str = Field(min_length=1, max_length=2000)
    caption: str = Field(default='', max_length=500)
    source: str = Field(default='', max_length=2000)
    is_demo: bool = False
    _url = field_validator('url')(resource_url)


class Active(FormModel):
    is_active: bool
