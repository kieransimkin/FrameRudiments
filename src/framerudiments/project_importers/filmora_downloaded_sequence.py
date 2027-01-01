"""Downloaded, descriptor-bound PNG animation and external AI workflow boundaries."""
from hashlib import sha256
from pathlib import Path
from xml.etree.ElementTree import ParseError
from ..io import parse_json, number
from ..effect_graph import EffectGraph
from .filmora_catalog_assets import _descriptor, _relative_file, _within, MAX_DESCRIPTOR
from . import pin

PLAYER=(3,1674414,"Aesthetic_Music_Player_Effect_05")
AI={
    (173,61681862,"Planet_in_Hand"):("1858004641993994293",("init_image",), "6ebd41eee6a4511d18f00562fcec9e1d8cafc6f9d21b350528857faf81527f56"),
    (172,63517410,"Smooth_Transition"):("1857728238211825727",("init_image","image_tail"),"13fe87e17c3cffd07e770aef65ac07ed3686071695dd3ce3f51eb26cec4d1f7b"),
}
IDENTITIES={PLAYER,*AI}
GUID="176027A5-565A-4074-8C0D-DBDBEC136A03"
TITLE="Aesthetic Music Player Effect 05"
PARAMS={"General_position_x","General_position_y","General_scale","rotate","rect_width","rect_height",
        "rect_position_x","rect_position_y","rect_bevel","rect_color","glow_color","circle_color","frame_rate"}
POSE={"General_position_x":"x","General_position_y":"y","General_scale":"scale","rotate":"rotation"}


def inspect_sequence(directory,identity):
    try:
        directory=Path(directory)
        if identity in AI:
            workflow,inputs,digest=AI[identity]
            path=_relative_file(directory,"config.json",{".json"})
            if not 0<path.stat().st_size<=MAX_DESCRIPTOR:
                return None
            raw=path.read_bytes()
            if sha256(raw).hexdigest()!=digest:
                return None
            doc=parse_json(raw.decode("utf-8-sig"))
            if len(doc)!=1 or doc[0]["workflow_id"]!=workflow or doc[0]["required_image_count"]!=len(inputs):
                return None
            pp=doc[0]["params"]
            if len(pp)!=1:
                return None
            fields=pp[0]["paraslist"]
            names=tuple(x["pramas_name"] for x in fields if x["params_limit_type"]=="image" and x["user_change"] is True)
            if names!=inputs or not any(x["pramas_name"]=="duration_string" and x["default"]=="5" for x in fields):
                return None
            return {"kind":"external-ai-template","descriptor_sha256":digest,
                    "input_slots":list(inputs),"nominal_duration_seconds":5,
                    "comparison_scope":"native-edge-mesh-only" if len(inputs)==2 else "external-ai-workflow-boundary"}
        if identity!=PLAYER:
            return None
        xml,xd=_descriptor(_relative_file(directory,"filter.xml",{".xml"}))
        if (xml.tag!="Filter" or {x.tag for x in xml}!={"GUID","Name","Transition","GPUFilter"}
                or xml.findtext("GUID")!=GUID or xml.findtext("Name")!=TITLE or xml.findtext("Transition")!="0"
                or xml.findtext("GPUFilter/ConfigFile")!=TITLE+".conf"):
            return None
        conf=_relative_file(directory,TITLE+".conf",{".conf"})
        if not 0<conf.stat().st_size<=MAX_DESCRIPTOR:
            return None
        raw=conf.read_bytes()
        digest=sha256(raw).hexdigest()
        descriptor=raw.decode("utf-8-sig")
        # Exact installed metadata repeats three non-render colour UI labels.
        if digest=="d00417d67152035589b7d42ef307f155dc427a6193408517765d91c06826cdc8":
            descriptor=descriptor.replace('"UIType": "Color",',"",3)
        doc=parse_json(descriptor)
        if doc["GUID"]!="time-"+GUID or doc["NAME"]!=TITLE or doc["TEXTURES"]!=[{"TYPE":"image","FILE":"Music Player 05[125].png"}]:
            return None
        timeline,td=_descriptor(_relative_file(directory,"data.xml",{".xml"}))
        properties={x.attrib["key"]:x.attrib["value"] for x in timeline.findall("Properties/Property")}
        if properties.get("Render.RangeFrameNumber")!="Start:0, End:124" or properties.get("Render.Framerate")!="[25, 1]: 25.0000000 ":
            return None
        params={}
        for p in doc["PARAMS"]:
            key=p["NAME"]
            if key in params or p["TYPE"] not in ("float","int"):
                return None
            number(p["DEFAULT"],key,minimum=p["MIN"],maximum=p["MAX"])
            params[key]={"default":p["DEFAULT"],"min":p["MIN"],"max":p["MAX"]}
        if set(params)!=PARAMS or params["frame_rate"]["default"]!=25:
            return None
        files=[x for x in directory.iterdir() if x.suffix.casefold()==".png"]
        expected={f"Music player 05{i:04}.png".casefold() for i in range(250)}
        if len(files)!=250 or {x.name.casefold() for x in files}!=expected or any(not x.is_file() or x.is_symlink() for x in files):
            return None
        return {"kind":"pinned-rgba-animation","filter_sha256":xd,"config_sha256":digest,
                "timeline_sha256":td,"controls":params,"declared_frames":125,"installed_frames":250,
                "comparison_scope":"declared-first-cycle-visual-plate"}
    except (KeyError,ValueError,TypeError,IndexError,OSError,AttributeError,ParseError):
        return None


def sequence_graph(row,profile_root,progress,controls):
    recipe=row["download_sequence_recipe"]
    identity=(row["resource_type"],row["resource_id"],row["slug"])
    folder=_within(_within(profile_root,row["local_package"]),recipe["data_directory"])
    if inspect_sequence(folder,identity)!={k:v for k,v in recipe.items() if k!="data_directory"}:
        raise ValueError("Installed animation or AI descriptor changed")
    if identity in AI:
        if identity[0]!=172:
            raise ValueError("External image-to-video AI workflow requires an explicitly supplied generated plate")
        if controls is not None:
            raise ValueError("Native edge mesh comparison uses its existing controls")
        graph={"nodes":[{"id":"a","type":"source"},{"id":"b","type":"source"},
                        {"id":"result","type":"transition","inputs":["a","b"],
                         "transition_style":"edge_mesh_strong_morph","progress":progress}],"output":"result"}
    else:
        from ..pinned_overlay import validate_overlay_node
        controls={} if controls is None else controls
        if not isinstance(controls,dict) or set(controls)-set(POSE):
            raise ValueError("Only observed PNG plate pose controls are available")
        defaults=recipe["controls"]
        pose={}
        for key,target in POSE.items():
            d=defaults[key]
            pose[target]=number(controls.get(key,d["default"]),key,minimum=d["min"],maximum=d["max"])
        frame=min(124,int(progress*125))
        asset=pin(_relative_file(folder,f"Music player 05{frame:04}.png",{".png"}))
        node=validate_overlay_node({"id":"result","type":"pinned_overlay","inputs":["a"],
                "overlay_asset":asset,"overlay_layout":"rgba_image","overlay_frame":0,
                "overlay_pose":pose})
        graph={"nodes":[{"id":"a","type":"source"},node],"output":"result"}
    EffectGraph(graph)
    return graph
