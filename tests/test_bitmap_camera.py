"""Deep Zoom reads source detail, never a resized compositor plate."""
from contextlib import closing
from math import ceil
from types import SimpleNamespace

import pytest
from PIL import Image

from framerudiments import Compositor, Project
from framerudiments.bitmap_camera import DeepZoomBitmap
from framerudiments.effect_graph import EffectGraph
from framerudiments.effect_graph_gpu import GPUUnsupported
from test_effect_graph_fields_project import project
from test_music_motion import record

__all__ = ["project"]


def make_pyramid(base, size=(65, 49), tile=16, overlap=1):
    base.mkdir(parents=True, exist_ok=True)
    manifest = base / "mosaic.dzi"
    manifest.write_text(
        f'<Image TileSize="{tile}" Overlap="{overlap}" Format="png" '
        'xmlns="http://schemas.microsoft.com/deepzoom/2008">'
        f'<Size Width="{size[0]}" Height="{size[1]}"/></Image>', encoding="utf-8",
    )
    image = Image.new("RGBA", size)
    image.putdata([((x*15) % 256, (y*17) % 256, (x+y)%256, 255 - 80*((x+y)%2))
                   for y in range(size[1]) for x in range(size[0])])
    bitmap = DeepZoomBitmap(manifest)
    for level in range(bitmap.max_level+1):
        w, h = bitmap.level_size(level)
        mip = image.resize((w, h), Image.Resampling.BOX)
        for y in range(ceil(h/tile)):
            for x in range(ceil(w/tile)):
                out = bitmap.root / bitmap.tile_name(level, x, y)
                out.parent.mkdir(exist_ok=True, parents=True)
                mip.crop((max(x*tile-overlap, 0), max(y*tile-overlap, 0),
                          min((x+1)*tile+overlap, w), min((y+1)*tile+overlap, h))).save(out)
    return manifest, bitmap, image


def test_native_zoom_reads_an_exact_alpha_rgba_crop_across_seams(tmp_path):
    _, bitmap, source = make_pyramid(tmp_path)
    size = (31, 21)
    config = dict(field_camera_zoom=bitmap.native_zoom(size), field_camera_pan=[-4/65, 2/49])
    out = bitmap.render(size, config)
    expected = source.crop((13, 16, 44, 37))
    assert out.tobytes() == expected.tobytes()
    assert bitmap._cached_tile.cache_info().currsize == 6


def test_full_fit_keeps_aspect_ratio_and_only_reads_preview_tiles(tmp_path):
    _, bitmap, _ = make_pyramid(tmp_path)
    camera = bitmap.plan((32, 32), {})
    assert camera.destination == (0, 4, 32, 28)
    assert camera.level < bitmap.max_level
    assert bitmap.render((32, 32), {}).getchannel("A").getbbox() == camera.destination
    assert bitmap.render((32, 32), {"field_camera_pan": [2, 2]}).getbbox() is None


def test_gigapixel_planning_memory_tracks_canvas_not_bitmap_area(tmp_path):
    dzi = tmp_path / "orion.dzi"
    dzi.write_text('<Image TileSize="256" Overlap="1" Format="jpg">'
                   '<Size Width="55320" Height="57844"/></Image>')
    bitmap = DeepZoomBitmap(dzi)
    size = (1080, 1080)
    native = bitmap.native_zoom(size)
    final = bitmap.windows(size, {"field_camera_zoom": native})
    assert len(final) == 1 and final[0][0].level == 16 and final[0][0].step == 1
    assert len(set(bitmap.tiles(final[0][0]))) <= 36
    start = bitmap.windows(size, {})
    assert {window.level for window, _ in start} == {10, 11}
    for window, _ in start:
        left, top, right, bottom = window.roi
        assert right-left <= size[0]*2 + 6 and bottom-top <= size[1]*2 + 6
    assert bitmap._cached_tile.cache_info().currsize == 0


def test_no_silent_fallback_or_truncated_tile(tmp_path):
    _, bitmap, _ = make_pyramid(tmp_path)
    (bitmap.root / "7/1_1.png").unlink()
    cfg = dict(field_camera_zoom=bitmap.native_zoom((19, 19)))
    with pytest.raises(ValueError, match=r"7[/\\]1_1\.png"):
        bitmap.render((19, 19), cfg)
    Image.new("RGB", (1, 1)).save(bitmap.root / "7/1_1.png")
    with pytest.raises(ValueError, match="invalid tile dimensions"):
        bitmap.render((19, 19), cfg)


def test_graph_controls_reports_and_strict_backend(tmp_path):
    make_pyramid(tmp_path)
    spec = {"nodes": [dict(id="frame", type="source"), dict(id="cam", type="bitmap_camera",
            inputs=["frame"], bitmap_manifest="mosaic.dzi")], "output": "cam"}
    graph = EffectGraph(spec, asset_base=tmp_path)
    image = Image.new("RGBA", (32, 32), "#ff00ff")
    before = graph.render({"frame": image})
    param = {("cam", "field_camera_pan.y"): -.2, ("cam", "field_camera_zoom"): 2}
    after = graph.render({"frame": image}, parameter_values=param)
    assert before.tobytes() != after.tobytes()
    assert graph.apply_control_values(param).render({"frame": image}).tobytes() == after.tobytes()
    contract = graph.backend_plan({"frame": image.size})
    assert contract['nodes']['cam']['alpha_owner'] == 'cam'
    assert contract['nodes']['cam']['selected_backend'] == 'cpu'
    assert 'field_camera_border' not in graph.control_descriptors('cam')
    with pytest.raises(GPUUnsupported, match='bitmap_camera'):
        graph.render({"frame": image}, gpu_strict=True)


def test_project_local_flight_peak_binding_and_reverse_seek(project):
    make_pyramid(project.base, (257, 255), 64)
    data = dict(project.data)
    data['effect_graph'] = {'nodes': [dict(id='background', type='source'),
        dict(id='cam', type='bitmap_camera', inputs=['background'], bitmap_manifest='mosaic.dzi',
             field_camera_timeline=dict(clock='output_seconds', keyframes=[
                 dict(at=0, pan=[0, 0], zoom=1), dict(at=1, pan=[.2, -.1], zoom=4)])),
    ], 'output': 'cam'}
    ref = record(project.base)
    data['effect_graph_controls'] = [
        dict(node='cam', property='field_camera_zoom', axis='level', range=[1, 1.2], combine='multiply',
             motion=dict(kind='analysis', file=ref, axes=['peak'], interpolate=False)),
        dict(node='cam', property='field_camera_drift.y', axis='x', range=[-.03, .03],
             motion=dict(kind='named', pattern='sway')),
    ]
    p = Project(data, project.base)
    with closing(Compositor(p)) as comp:
        samples = [comp.effect_graph_controls.values(comp.context(f), comp.effect_graph) for f in (0, 15, 30)]
        assert samples[0][('cam', 'field_camera_zoom')] == 1
        assert samples[2][('cam', 'field_camera_zoom')] == pytest.approx(2.4)
        assert len({s[('cam', 'field_camera_drift.y')] for s in samples}) > 1
        frames = {f: comp.frame(f, apply_quality=False)[0].tobytes() for f in (0, 15, 30)}
        assert len(set(frames.values())) == len(frames)
    with closing(Compositor(p)) as seek:
        for f in reversed(frames):
            assert seek.frame(f, apply_quality=False)[0].tobytes() == frames[f]


@pytest.mark.parametrize('payload', [
    '<!DOCTYPE Image [<!ENTITY x "1">]><Image />',
    '<Image TileSize="0" Overlap="0" Format="png"><Size Width="10" Height="10"/></Image>',
    '<Image TileSize="16" Overlap="0" Format="png"><Size Width="10" Height="10"/><DisplayRect/></Image>',
])
def test_invalid_descriptors_rejected(tmp_path, payload):
    path = tmp_path/'invalid.dzi'
    path.write_text(payload)
    with pytest.raises(ValueError, match='Deep Zoom'):
        DeepZoomBitmap(path)


def test_optional_descriptor_pin_is_checked(tmp_path):
    manifest, _, _ = make_pyramid(tmp_path)
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        DeepZoomBitmap(manifest, digest='0'*64)


def test_subpixel_path_is_continuous_at_mip_change(tmp_path):
    _, bitmap, _ = make_pyramid(tmp_path)
    size = (27, 27)
    a, b = [bitmap.render(size, {"field_camera_zoom": bitmap.native_zoom(size) / spp})
            for spp in (2 + 1e-7, 2 - 1e-7)]
    assert max(abs(x-y) for x,y in zip(a.convert('RGBa').tobytes(), b.convert('RGBa').tobytes())) <= 2


def test_timeline_parameters_are_not_mutated(tmp_path):
    make_pyramid(tmp_path)
    spec = {"nodes": [dict(id="frame", type="source"), dict(id="cam", type="bitmap_camera",
            inputs=["frame"], bitmap_manifest="mosaic.dzi", field_camera_timeline=dict(
                clock="output_seconds", keyframes=[dict(at=0, zoom=1), dict(at=1, zoom=3)]))],
            "output": "cam"}
    g = EffectGraph(spec, asset_base=tmp_path)
    s = {"frame": Image.new("RGBA", (32, 32))}
    a = g.render(s, context=SimpleNamespace(output_seconds=0))
    b = g.render(s, context=SimpleNamespace(output_seconds=1))
    assert a.tobytes() != b.tobytes()
    assert g.nodes['cam'].config == spec['nodes'][1]


def test_timeline_planner_uses_native_bitmap_not_graph_input(tmp_path, monkeypatch):
    from framerudiments.raster_detail import RasterMovesSession

    def upscale(self, parent, mask=None, **options):
        self.generated_tiles += 1
        return parent.resize((2 * parent.width, 2 * parent.height), Image.Resampling.BICUBIC)

    monkeypatch.setattr(RasterMovesSession, "tile", upscale)
    _, bitmap, _ = make_pyramid(tmp_path, (80, 60))
    spec = {"nodes": [
        {"id": "frame", "type": "source"},
        {"id": "cam", "type": "bitmap_camera", "inputs": ["frame"], "bitmap_manifest": "mosaic.dzi",
         "rastermoves_zoom": {"lod_prebuild": True, "tile_size": 64},
         "field_camera_timeline": {"clock": "output_seconds", "keyframes": [
             {"at": 0, "center": [0.5, 0.5], "zoom": 2},
             {"at": 1, "zoom": 8},
             {"at": 2, "center": [0.5, 0.5]},
             {"at": 3, "center": [0.3, 0.65]},
         ]}},
    ], "output": "cam"}
    source = Image.new("RGBA", (32, 24), "magenta")
    with closing(EffectGraph(spec, asset_base=tmp_path)) as graph:
        def at(seconds):
            return graph.render({"frame": source}, context=SimpleNamespace(output_seconds=seconds))

        assert at(0).tobytes() == bitmap.render(source.size, {"field_camera_zoom": 2}).tobytes()
        report = graph.rastermoves_reports()["cam"]
        assert set(report["timeline_depth_coverage"]) == {1, 2}
        assert report["timeline_depth_coverage"][2]["available_zoom"] == 10
        assert at(2).tobytes() != at(3).tobytes()
        assert graph.rastermoves_reports()["cam"]["model_calls"] == 0
