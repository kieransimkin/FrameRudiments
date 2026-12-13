import pytest

from framerudiments import HydroWeatherRenderer


def test_reject_unknown_rain_method():
    with pytest.raises(ValueError, match="droplets"):
        HydroWeatherRenderer((80, 60), "rain", method="mistake")
