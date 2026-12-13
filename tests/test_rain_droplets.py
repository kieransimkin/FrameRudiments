import pytest

from framerudiments import HydroWeatherRenderer


def test_reject_unknown_rain_method():
    with pytest.raises(ValueError, match="droplets"):
        HydroWeatherRenderer((80, 60), "rain", method="mistake")


def test_droplets_seek_drive_and_wind():
    pytest.importorskip("moderngl")
    rain = HydroWeatherRenderer((320, 180), "rain", method="droplets", seed=17)
    try:
        first = rain.render(3.25)
        assert first.getbbox()
        assert first.tobytes() != rain.render(3.25 + 1/60).tobytes()
        assert first.tobytes() != rain.render(3.25, controls={"wind": -6}).tobytes()
        assert rain.render(3.25, drive=0).getbbox() is None
        assert first.tobytes() == rain.render(3.25).tobytes()
    finally:
        rain.close()
