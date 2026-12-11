"""Qualify an explicitly configured calendar on the existing ISF source clock."""
from contextlib import closing
from fractions import Fraction

import pytest

from framerudiments import Compositor
from framerudiments.isf_catalogue import inspect_bank
from framerudiments.sonic_isf import _date_at, _date_start
from test_isf_feedback_bank import need_context, pixel, project


@pytest.mark.parametrize("value", [
    None, 2026, "2026-12-31", "2026-12-31T23:59:59+01:00",
    "2026-02-29T00:00:00Z", "2026-12-31T23:59:60Z", "9999-12-31T23:59:59.999999Z",
])
def test_invalid_or_overflowing_start_is_rejected(value):
    with pytest.raises(ValueError, match="date_start_utc"):
        _date_start(value, Fraction(1))


def test_utc_packing_at_leap_day_and_float_buffer_boundary():
    start = _date_start("2028-02-28T23:59:59.999Z", Fraction(1, 1))
    assert _date_at(start, 0)[:3] == (2028., 2., 28.)
    assert 86399.98 < _date_at(start, 0)[3] < 86400.
    assert _date_at(start, Fraction(1, 1000)) == (2028., 2., 29., 0.)


def test_date_required_only_when_a_checked_shader_reads_it(tmp_path):
    p, path = project(tmp_path, [{}], "gl_FragColor = vec4(DATE.a);")
    with pytest.raises(ValueError, match="date_start_utc"):
        Compositor(p)
    assert inspect_bank(tmp_path)["files"][0]["requires_date_start_utc"] is True

    p, _ = project(tmp_path, [{}], "// DATE in a comment\ngl_FragColor = vec4(1.);",
                   extras={"date_start_utc": "2026-01-01T00:00:00Z"})
    with pytest.raises(ValueError, match="only used"):
        Compositor(p)
    assert inspect_bank(tmp_path)["files"][0]["requires_date_start_utc"] is False


@pytest.mark.isf_gl
def test_midnight_exact_in_every_pass_after_seek_and_repeat(tmp_path):
    need_context()
    p, _ = project(
        tmp_path,
        [{"TARGET": "state", "PERSISTENT": True, "WIDTH": 1, "HEIGHT": 1}, {}],
        """
        if (PASSINDEX == 0) {
            gl_FragColor = vec4(DATE.z / 255., DATE.y / 255., 0., 1.);
        } else {
            vec4 state = IMG_PIXEL(state,vec2(.5));
            gl_FragColor = vec4(state.rg, DATE.z / 255., 1.);
        }
        """,
        extras={"date_start_utc": "2026-12-31T23:59:59.750Z"},
    )
    with closing(Compositor(p, layer_cache=False)) as comp:
        assert pixel(comp, 14) == (31, 12, 31)
        assert pixel(comp, 15) == (1, 1, 1)
        assert pixel(comp, 74) == (31, 12, 31)
        assert pixel(comp, 75) == (1, 1, 1)
        assert pixel(comp, 0) == (31, 12, 31)
        assert comp.layers[0].isf.evidence["date_start_utc"] == "2026-12-31T23:59:59.750Z"
    with closing(Compositor(p, layer_cache=False)) as cold:
        assert pixel(cold, 15) == (1, 1, 1)
