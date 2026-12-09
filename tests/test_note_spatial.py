"""Native spatial score depth, clocks, source-track binding and seek stability."""

from array import array
from contextlib import closing
import math

from PIL import Image
import pytest

from framerudiments import Compositor, Project
from framerudiments.note_spatial import box_corners, raster_box
import test_note_suite as fixtures
from test_note_visualisers import interval, project_with, write_notes

source, named = fixtures.source, fixtures.named


def test_near_and_far_boxes_resolve_by_depth_not_submission_order():
    size = (64, 64)
    far = (box_corners(15, 49, 13, 51, 5, 6), (255, 20, 10, 255))
    near = (box_corners(22, 43, 23, 42, 2, 3), (10, 255, 20, 255))

    def plot(shapes):
        image = Image.new("RGBA", size)
        depth = array("f", [math.inf]) * (64 * 64)
        for verts, colour in shapes:
            assert all(v[2] > 0 for v in verts)
            raster_box(image.load(), depth, size, verts, colour)
        return image, depth

    forward, near_depth = plot((far, near))
    backward, _ = plot((near, far))
    assert forward.tobytes() == backward.tobytes()
    assert near_depth[32 * 64 + 32] == 2
    assert forward.getpixel((32, 32))[1] > forward.getpixel((32, 32))[0]
    assert forward.getpixel((16, 16))[0] > forward.getpixel((16, 16))[1]


@pytest.mark.parametrize("camera", ["fixed", "orbit"])
def test_views_share_exact_playhead_and_preserve_note_tails(named, camera):
    pin = write_notes(
        named,
        [
            interval(key=62, start=0.25, end=0.9, release_seconds=0.5, track=2),
            interval(key=62, start=0.25, end=0.6, track=5),
            interval(key=65, start=0.75, end=0.75, track=5),
        ],
    )
    project = project_with(named, pin, "spatial-score", spatial={"camera": camera})
    with closing(Compositor(project, layer_cache=False)) as c:
        before = c.frame(24)[0].tobytes()
        a = c.frame_reports()["notes"]
        assert a["playhead_output_seconds"] == 0.4
        assert a["planes"] == [{"id": 2, "sounding_keys": [62]}, {"id": 5, "sounding_keys": [62]}]
        assert a["body_prisms"] == 2 and a["pedal_prisms"] == 1
        assert a["depth_pixel_writes"] > 0
        c.frame(45)
        b = c.frame_reports()["notes"]
        assert b["planes"][0]["sounding_keys"] == [62]
        assert b["planes"][1]["sounding_keys"] == []
        assert b["onset_chips"] == 1 and b["active_keys"] == []
        assert (a["camera_yaw_degrees"] != b["camera_yaw_degrees"]) == (camera == "orbit")
        assert c.frame(24)[0].tobytes() == before


def test_channel_grouping_tiny_view_and_selection(source):
    pin = write_notes(
        source, [interval(channel=2, track=1), interval(channel=2, track=2), interval(channel=4, track=1)]
    )
    project = project_with(
        source, pin, "spatial-score", labels=False, channels=[2], spatial={"group_by": "channel"}
    )
    project.data["layers"][0]["bounds"] = [0, 0, 1, 1]
    with closing(Compositor(Project(project.data, project.base))) as c:
        c.frame(20)
        assert c.frame_reports()["notes"]["planes"] == [{"id": 2, "sounding_keys": [60]}]


def test_overview_budget_and_fixed_camera_validation(source):
    pin = write_notes(source, [interval(), interval(key=61)])
    for spatial, error in [
        ({"camera": "fixed", "orbit_degrees": 10}, "orbit settings"),
        ({"time_mode": "overview", "max_visible_notes": 1}, "overview exceeds"),
    ]:
        with pytest.raises(ValueError, match=error):
            Compositor(project_with(source, pin, "spatial-score", labels=False, spatial=spatial))
