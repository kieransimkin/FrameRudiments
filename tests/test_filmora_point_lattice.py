import json
import numpy as np
import pytest
from PIL import Image

from framerudiments.effect_graph import EffectGraph
from framerudiments.point_lattice import projected_lattice
from framerudiments.project_importers.filmora_catalog import _builtin_groups,annotate_native_comparisons,catalog_preview_graph
from framerudiments.project_importers.filmora_nested_3d import IDENTITIES

DEFAULTS={"uShape":0,"uSizeX":500,"uSizeY":500,"uSizeZ":500,"uParticleInX":100,
 "uParticleInY":100,"uParticleInZ":3,"uIsRandomParticleSize":0,"uParticleSize":2,
 "uDisperseX":0,"uDisperseY":0,"uDisperseZ":0,"uTwist":0,"uIsFractalField":0,
 "uEnableLightingPoint0":0,"center_x":0,"center_y":0,"rotate_x":0,"rotate_y":0,"rotate_z":0}


def test_lattice_uses_all_world_vertices_and_camera_depth():
    spec={"counts":[100,100,3],"extents":[6,6,6],"camera":{},"color":"cyan"}
    points,depth=projected_lattice((128,96),spec)
    assert points.shape==(30000,2) and sorted(set(depth))==[17,20,23]
    tilted,z=projected_lattice((128,96),spec,(15,25,0))
    assert not np.allclose(tilted,points) and len(np.unique(z))>3
    single,_=projected_lattice((128,96),dict(spec,counts=[1,1,1]))
    assert single.tolist()==[[64,48]]
    with pytest.raises(ValueError,match="bounded XYZ"):
        projected_lattice((128,96),dict(spec,counts=[100,100,100]))


def test_installed_form_particle_lattice(tmp_path):
    name="FormParticleUnity"
    rel,guid=IDENTITIES[name]
    file=tmp_path/"resources/wfx_effect/nle_default/BaseFilter"/name/rel
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps({"GUID":guid,"PARAMS":[{"NAME":k,"DEFAULT":v} for k,v in DEFAULTS.items()]}))
    report=annotate_native_comparisons({"entries":_builtin_groups(tmp_path)})
    row=next(x for x in report["entries"] if x["name"]==name)
    assert row["native_status"]=="requires-local-nested-descriptor"
    with pytest.raises(ValueError,match="Explicit world_extents"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path)
    controls={"world_extents":[6,6,6],"color":"cyan","diameter_px":.8}
    spec=catalog_preview_graph(report,row["key"],install_root=tmp_path,canvas=(128,96),visual_controls=controls)
    assert spec["nodes"][-1]["optic_lattice_spec"]["counts"]==[100,100,3]
    # Rendering a smaller authored lattice checks the same projection and
    # stamp code without repeating 30k CPU draws in every CI fixture.
    spec["nodes"][-1]["optic_lattice_spec"]["counts"]=[8,8,3]
    g=EffectGraph(spec)
    im=Image.new("RGBA",(128,96),"red")
    def frame(yaw):
        return g.render({"a":im},parameter_values={("points","optic_yaw"):yaw})
    a=frame(20)
    assert a.getbbox() and a.getpixel((0,0))[3]==0
    assert a.tobytes()!=frame(35).tobytes() and a.tobytes()==frame(20).tobytes()
    assert g.render({"a":im},parameter_values={("points","optic_mix"):0}).tobytes()==im.tobytes()
    file.write_bytes(file.read_bytes()+b" ")
    with pytest.raises(ValueError,match="changed"):
        catalog_preview_graph(report,row["key"],install_root=tmp_path,visual_controls=controls)
