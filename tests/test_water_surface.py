"""Ocean math and admission guards without a GPU or neural dependencies."""
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from framerudiments import WaterSurface, HydroWeatherRenderer


@pytest.mark.parametrize("method", ["gerstner", "fft"])
def test_seeded_source_clock_normals_drive_and_backward_seek(method):
    a = WaterSurface(method, grid=64, seed=41)
    b = WaterSurface(method, grid=64, seed=41)
    first, normals = a.sample(17.25)
    assert first.shape == normals.shape == (64,64,4)
    assert first.dtype == normals.dtype == np.float32
    assert np.isfinite(first).all() and np.isfinite(normals).all()
    assert np.allclose(np.linalg.norm(normals[...,:3],axis=-1),1,atol=1e-6)
    assert np.array_equal(first,b.sample(17.25)[0])
    assert not np.array_equal(first,a.sample(17.25+1/60)[0])
    a.sample(111.5)
    assert np.array_equal(first,a.sample(17.25)[0])
    assert np.allclose(a.displacement(17.25,drive=.5),a.displacement(17.25)*.5)
    zero, flat = a.sample(17.25,drive=0)
    assert not zero.any()
    assert np.allclose(flat[...,:3],[0,1,0])
    assert not np.array_equal(first,WaterSurface(method,grid=64,seed=42).sample(17.25)[0])


def test_spectral_evolution_is_hermitian_and_has_no_dc_offset():
    field = WaterSurface("fft",grid=64)
    phase = np.exp(1j*field.omega*6.25)
    spectrum = field.h0*phase+field.h0_negative_conjugate*np.conj(phase)
    height = np.fft.ifft2(spectrum)
    assert abs(height.imag).max() < 1e-10
    assert abs(height.real.mean()) < 1e-10
    assert height.real.std() > .01


def test_gerstner_steepness_bound_and_periodic_modes():
    field = WaterSurface("gerstner",choppiness=.95)
    assert sum(field.q*k*amp for _,k,amp,_ in field.waves) <= .95000001
    for vector,_,_,_ in field.waves:
        assert np.allclose(vector*field.patch_size/(2*np.pi),np.rint(vector*field.patch_size/(2*np.pi)))
    assert field.sample(0)[1][...,1].min() > 0
    assert not np.array_equal(field.displacement(0),WaterSurface("gerstner",wind_speed=24).displacement(0))


@pytest.mark.parametrize("settings", [
    {"grid":33},{"grid":512},{"grid":True},{"seed":-1},{"amplitude":float("nan")},
    {"amplitude":4.1},{"choppiness":1},{"wind_speed":0},{"patch_size":8},
])
def test_invalid_surface_contract(settings):
    with pytest.raises(ValueError):
        WaterSurface(**settings)


@pytest.mark.parametrize("size,kind,settings", [
    ((7680,7680),"water",{}),((True,180),"rain",{}),
    ((320,180),"rain",{"shutter_seconds":0}),((320,180),"rain",{"wind":float("inf")}),
    ((320,180),"water",{"sun_direction":[0,0,0]}),((320,180),"water",{"unknown":1}),
])
def test_hydro_rejects_invalid_values_before_allocating(size,kind,settings):
    with pytest.raises(ValueError):
        HydroWeatherRenderer(size,kind,**settings)


def test_device_limit_guard_releases_owned_context(monkeypatch):
    closed = []
    class Context:
        info = {"GL_MAX_TEXTURE_SIZE":1024}
        def __enter__(self): return self
        def __exit__(self,*_): return None
        def release(self): closed.append(True)
    monkeypatch.setitem(sys.modules,"moderngl",SimpleNamespace(create_standalone_context=lambda **_:Context()))
    with pytest.raises(ValueError,match="GPU texture limit"):
        HydroWeatherRenderer((3840,2160))
    assert closed == [True]
