"""Allocation guards must fail before shaders or large textures are created."""
import sys
from types import SimpleNamespace

import pytest

from framerudiments.weather_renderer import WeatherRenderer


@pytest.mark.parametrize("size,settings,message", [
    ((7680, 7680), {}, "output exceeds sixteen megapixels"),
    ((320, 180), {"viewport": [7680, 7680], "dpr": 2}, "native canvas exceeds sixteen megapixels"),
    ((320, 180), {"dpr": 2.01}, "weather DPR"),
])
def test_oversized_weather_rejected_before_gpu(size, settings, message):
    with pytest.raises(ValueError, match=message):
        WeatherRenderer(size, "fog", **settings)


@pytest.mark.parametrize("limit", [0, 1024])
def test_hardware_texture_limit_is_checked_and_context_closed(monkeypatch, limit):
    released = []
    class Context:
        info = {"GL_MAX_TEXTURE_SIZE": limit}
        def __enter__(self): return self
        def __exit__(self, *_): return None
        def release(self): released.append(True)
    context = Context()
    monkeypatch.setitem(sys.modules, "moderngl", SimpleNamespace(create_standalone_context=lambda **_: context))
    with pytest.raises(ValueError, match="exceeds GPU texture limit"):
        WeatherRenderer((3840, 2160), "snow", viewport=[1920, 1080], dpr=2)
    assert released == [True]
