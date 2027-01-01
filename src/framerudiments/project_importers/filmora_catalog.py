"""Read-only installed Filmora coverage inventory and native graph comparisons.

Catalogue availability, native comparison, observed WFP binding and measured
output parity are deliberately different claims. Never read vendor executable
shader content, download a resource, or copy proprietary media into the project.
"""
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import uuid

# Directory names are the actual native installation layout, not resource
# names inferred from marketing. Enumerate all children even when unmapped.
BUILTIN_GROUPS = {
    "video-transition": "resources/wfx_effect/Transition",
    "video-effect": "resources/wfx_effect/nle_default",
    "nested-video-effect": "resources/wfx_effect/nle_default/BaseFilter",
    "core-effect": "resources/wfx_effect/desc_core",
    "service-effect": "resources/wfx_effect/desc_service",
    "effect-plugin": "resources/wfx_effect/plugin",
    "video-merge": "resources/wfx_effect/VideoMerge",
    "boris-effect": "resources/ofx_effect/Boris",
    "newblue-effect": "resources/ofx_effect/NewBlue",
    "audio-effect": "resources/audio_effect",
    "audio-transition": "resources/transition",
    "default-transition": "configs/Transition/Default Transitions",
    "clip-motion": "configs/Motion",
    "animation-new": "configs/AnimationNew",
    "animation-keyframe": "configs/AnimationKeyFrame",
    "pan-zoom": "configs/PanZoom",
    "mask-preset": "configs/MaskPreset/default",
    "default-effect-normal": "sysconfigs/default_effect/normal",
    "default-effect-advanced": "sysconfigs/default_effect/advanced",
    "colour-curve": "sysconfigs/default_effect/advanced/CurveColor",
    "colour-lut-preset": "configs/ColorAnd3dLutPreset/default",
    "colour-lut-file": "configs/ColorAnd3dLutPreset/CubeLUTFiles",
}
# Exact installed registry resource type labels where confirmed. Retain all
# other resource types separately rather than pretend they are video effects.
TYPE_GROUPS = {
    2:"video-transition",3:"filter",4:"overlay",14:"background-removal",
    28:"clip-motion",34:"audio-reactive-effect",83:"colour-filter",
    89:"subject-effect",98:"sound-effect-transition",155:"subject-cutout",
    162:"visual-effect",164:"ai-relight",167:"ai-mosaic",171:"visual-effect",
    172:"ai-transition",173:"ai-effect",
}
MAX_METADATA=2*1024*1024
MAX_ROWS=100_000

# Exact Filmora 15.7.20 preset ID, slug and installed shader-config GUID
# where all three were observed. These use *existing* independent FR
# transitions; no vendor shader implementation is imported.
BUILTIN_TRANSITIONS = {
    "A679E80D-8647-4028-A366-6BFFEE34715A":(39136,"Cross_Zoom","CrossZoom","cross_zoom"),
    "976B2502-3B22-4dd4-AEB4-0AAA2C1E5AC8":(39147,"Doorway","DoorWay","doorway"),
    "667A322D-7351-44fd-AACC-17B0F766DA5F":(39150,"Erase","erase","wipe"),
    "FD4A4891-4E1C-4e05-B290-8195CC55E8C5":(39178,"Linear_Wipe","linear wipe","wipe"),
    "668D3D30-43B8-41ef-A222-86E7912A497E":(39195,"Pinwheel","Pinwheel","pinwheel"),
    "925C36FB-9EE1-4fca-899F-549D8328F2DC":(39200,"Push","push","slide_push"),
    "1EE81222-189E-4159-A917-D15EE518D2FF":(39206,"Roll_Clockwise","Roll_clockwise","roll_clockwise"),
    "97D5B991-903E-43bc-9B03-A808F74692D3":(39209,"Round_Zoom_Out","Round_zoom_out","round_pull"),
    "2D4099D2-9B28-437f-8FEB-2A7E25C0B549":(39235,"Skew_Right_Split","Skew_right_split","skew_split"),
}
# Verified installed IDs/slugs from local resource catalogue, new independent
# native comparisons. Asset-dependent and AI presets remain explicitly
# unqualified rather than silently discarding their assets.
TRANSITION_COMPARISONS = {
    (1653438,"2_Color_Dissolve_3"):"colour_distance",
    (1668922,"2_Fast_Zoom"):"fast_blur_zoom",
    (1668930,"2_Glitch_Dissolve"):"glitch_dissolve",
    (1479498,"Black_Reverse"):"reverse_black",
    (54562374,"Double_Zoom_Transition_01"):"double_zoom",
    (58933762,"Energy_Burst_Conversion_Transition_03"):"energy_burst",
    (30869510,"Fast_Blur_Dissolve"):"blur_dissolve",
    (30779594,"Flash_Zoom_In"):"flash_push",
    (30869066,"Flashback_Zoom"):"flashback",
    (15585794,"Glitter_Particles_Transition_01"):"glitter",
    (1509740821,"Happy_Holi_Transition_02_fg"):"holi",
    (6620242,"Holi_Celebration_Transition_03_16-9"):"holi",
    (59912190,"Movie_Light_Transition_10"):"light_pass",
    (31107438,"Neon_Mosaic_Transition_01new"):"neon_mosaic",
    (1925314,"Phantom_parallax_zoom_out_129036"):"phantom_out",
    (1875278,"Phantom_parallax_zoom_up_298692"):"phantom_up",
    (1925986,"RGB_Bloom_Transition_529728"):"rgb_bloom",
    (6321654,"RGB_Glitch_Transition_288477"):"glitch_dissolve",
    (15770506,"Random_Dissolve_02"):"random_dissolve",
    (30794458,"Shake_Zoom_In"):"shake_zoom",
    (358149,"Shape_Transitions_Pack_Transition_148"):"shape_split",
    (39236,"Star"):"star_iris",
    (39272,"Wormhole_1"):"wormhole",
}
# Builtin native comparisons that do not yet have an independently verified
# project resource ID. Direct use only, never implicit WFP conversion.
BUILTIN_TRANSITION_NAMES={
    "drop":"drop_in","Evaporate 1":"evaporate","fade":"dissolve",
    "fade_black":"dip_black","Kaleidoscope":"kaleidoscope",
    "Pixelate":"pixel_steps","Whirl 1":"whirl_in","Whirl 2":"whirl_out",
    "Twrl":"spiral_wipe","TrDissolve":"dissolve",
}
# Installed shader motions with existing independent native optical operators.
# A single progress sample is a comparison graph, not an imported shader.
SHADER_MOTION_COMPARISONS={
    (63541262,"Motion_Arc_Slide_In"):"arc_slide",
    (63556358,"Motion_Film_Roll_In"):"film_roll",
}
BUILTIN_OPTICS={
    ("boris-effect","BCC Cartoon Look"):"cartoon",
    ("boris-effect","BCC Damaged TV"):"vcr",
    ("boris-effect","BCC Lightning"):"lightning",
    ("boris-effect","BCC Mosaic"):"mosaic",
    ("boris-effect","BCC Pencil Sketch"):"pencil",
    ("boris-effect","BCC Tile Mosaic"):"mirror_tile",
    ("newblue-effect","Cartoonr Plus"):"cartoon",
    ("newblue-effect","Metallic"):"metal",
    ("newblue-effect","Mosaic"):"mosaic",
    ("newblue-effect","Oil"):"oil",
    ("newblue-effect","Old TV"):"vcr",
}

# Exact installed built-in folder identities whose perceptual family is already
# available in the independent optical implementation. The defaults are native
# comparison choices, never a vendor LUT or kernel claim.
BUILTIN_VIDEO_OPTICS = {
    "AsciiArt":"ascii","AmMosaic":"mosaic","Basic Blur":"box_blur",
    "Blur":"box_blur","Blur2":"box_blur","Boarder":"frame_border",
    "Bokeh_Paralax":"bokeh","Bubble":"bubbles","Cartoon":"cartoon",
    "Charcoal":"pencil","Chromatic Aberration":"rgb_split","Cinema_21_9":"film_bars",
    "ColorCorrection":"color_correction","ColorSketch":"pencil","ComicBook":"cartoon",
    "Diamonds":"diamonds","Disc 1":"disc","Emboss":"emboss","Enlarge":"magnify",
    "Equalize":"equalize","Extreme":"shake","FacetEyeVision":"lens_facets",
    "FilmGrain":"grain","Fisheye":"fisheye","Flip":"mirror_x","Flip Up":"mirror_y",
    "FocusColor":"selective_colour","Frosted":"frost","FuzzyImg":"box_blur",
    "Glow":"afterglow","Grey":"mono","HueShift":"hue_shift",
    "InkWell":"ink","Kaleidoscope":"kaleido","LensFlare":"flare",
    "LumaSharpen":"sharpen","magnifier":"magnify","Mirror":"mirror_x",
    "Mosaic":"mosaic","Mosaic 1":"mosaic","Mosaic 2":"mosaic",
    "Pixelated_Edges":"edge_pixelate","Plexus_Particles":"plexus",
    "Progress Bar Color 02":"progress_bar","Rainbow1":"rainbow","Rainbow2":"rainbow",
    "RainDrop":"rain","Retro":"retro","Ribbon":"ribbon","Rings":"vortex_rings",
    "Ripple 1":"waves","Ripple 2":"waves","Scales":"scales","Sharp":"sharpen",
    "Sketch":"pencil","Slant Blur":"directional","SmartDeNoise":"denoise",
    "Snow 2":"snow","Static":"grain","TVWall":"tile","Textile":"woven",
    "Tunnel":"tunnel","VCR distortion":"vcr","VideoWall":"tile",
    "VignetteOverlay":"vignette","VignetteRadius":"vignette",
    "VignetteWhite":"white_vignette","Vintage":"retro","WaterRipple":"waves",
    "Whirl":"vortex","WindowShades":"blinds","Woven":"woven",
    **{f"Black & White {i}":"mono" for i in range(1,6)},
    **{f"Jigsaw_{letter}":"jigsaw" for letter in "ABCDEF"},
}
BUILTIN_VIDEO_CHAINS={
    "BW_Noise":("mono","grain"),"Grey Grid":("mono","checker"),
    "Old video":("vcr","grain"),"WS_OLD_PHOTO":("sepia","grain"),
}
# Only processors already in the native audio DAG. Comparison parameters are
# explicit modest defaults, not guessed Filmora authored parameters.
BUILTIN_AUDIO={
    "clip_volume":({"type":"gain_db","gain_db":-3},),
    "media_volume":({"type":"gain_db","gain_db":-3},),
    "volume":({"type":"gain_db","gain_db":-3},),
    "compressor":({"type":"compressor","threshold_db":-18,"ratio":4},),
    "equalizer":({"type":"peaking_eq","frequency_hz":1000,"q":1,"gain_db":3},),
    "echo":({"type":"delay","duration":{"seconds":"1/4"},"feedback":"1/3"},),
    "phone":({"type":"bandpass","frequency_hz":1300,"q":"7/10"},),
    "voice_change_phone":({"type":"bandpass","frequency_hz":1300,"q":"7/10"},),
    "voice_change_radio":({"type":"bandpass","frequency_hz":1700,"q":"4/5"},),
    "walkie_talkie":({"type":"bandpass","frequency_hz":1800,"q":1},),
    "audio_megaphone":({"type":"bandpass","frequency_hz":1500,"q":1},),
    "dehum":({"type":"notch","frequency_hz":50,"q":12},),
    "humming_denoise":({"type":"notch","frequency_hz":50,"q":12},),
    "variation_bass_boost":({"type":"low_shelf","frequency_hz":150,"gain_db":4},),
    "variation_bass_boost2":({"type":"low_shelf","frequency_hz":150,"gain_db":6},),
    "variation_super_bass":({"type":"low_shelf","frequency_hz":120,"gain_db":9},),
    "variation_treble_boost":({"type":"high_shelf","frequency_hz":3500,"gain_db":4},),
    "variation_mute":({"type":"gain","gain":0},),
}


def _json_file(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_METADATA:
        raise ValueError("Missing or oversized catalogue metadata")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _title(value, fallback):
    if isinstance(value,str):
        try:
            value=json.loads(value)
        except ValueError:
            return fallback
    if isinstance(value,dict) and isinstance(value.get("en"),str):
        return value["en"][:256]
    return fallback


def _app_version(root):
    if re.fullmatch(r"\d+(?:\.\d+){2,4}",root.name):
        return root.name
    raise ValueError("Select the actual versioned Filmora installation directory")


def _builtin_groups(app_root):
    rows=[]
    for kind,relative in BUILTIN_GROUPS.items():
        base=app_root/relative
        if not base.is_dir() or base.is_symlink():
            continue
        for item in sorted(base.iterdir(),key=lambda p:p.name.casefold()):
            if item.is_symlink() or not (item.is_file() or item.is_dir()):
                continue
            if kind in ("clip-motion","pan-zoom") and (not item.is_file() or item.suffix.lower()!=".conf"):
                continue
            if kind in ("animation-new","animation-keyframe","nested-video-effect") and not item.is_dir():
                continue
            key=f"builtin:{kind}:{item.stem if item.is_file() else item.name}"
            record={"key":key,"kind":kind,"name":item.stem if item.is_file() else item.name,
                    "availability":"installed-builtin","location":str(item.relative_to(app_root)).replace("\\","/"),
                    "descriptors":[]}
            if kind in ("animation-new","animation-keyframe") and (item/"info.json").is_file():
                try:
                    info=_json_file(item/"info.json")
                    title=info.get("name") or info.get("title")
                    if isinstance(title,str) and title:
                        record["name"]=title
                except (OSError,ValueError,TypeError):
                    pass
            if kind in ("clip-motion","animation-new","animation-keyframe","pan-zoom"):
                from .filmora_catalog_motion import inspect_motion_recipe,inspect_animation_folder,inspect_panzoom
                if kind=="clip-motion":
                    recipe=inspect_motion_recipe(item)
                elif kind=="pan-zoom":
                    recipe=inspect_panzoom(item)
                else:
                    recipe=inspect_animation_folder(item,kind)
                if recipe is not None:
                    record["motion_recipe"]=recipe
            if kind=="animation-new" and "motion_recipe" not in record:
                from .filmora_catalog_animation import inspect_animation_reference
                recipe=inspect_animation_reference(item)
                if recipe is not None:
                    record["animation_reference"]=recipe
            configs=[item] if item.is_file() and item.suffix.lower()==".conf" else []
            if item.is_dir():
                configs=sorted([*item.glob("*.conf"),*item.glob("description.json")])
            for config in configs:
                try:
                    obj=_json_file(config)
                    guid=obj.get("GUID") if isinstance(obj,dict) else None
                    safe={"name":config.name,"sha256":sha256(config.read_bytes()).hexdigest()}
                    if isinstance(guid,str):
                        safe["guid"]=str(uuid.UUID(guid))
                    if isinstance(obj,dict) and isinstance(obj.get("PARAMS"),list):
                        safe["parameter_count"]=len(obj["PARAMS"])
                    record["descriptors"].append(safe)
                except (OSError,ValueError,TypeError):
                    record["descriptors"].append({"name":config.name,"unparsed":True})
            if kind=="nested-video-effect" and item.is_dir():
                configs=sorted([*item.glob("*.conf"),*(item/"Data").glob("*.conf")])
                record["nested_descriptors"]=[]
                for config in configs:
                    try:
                        if config.is_symlink() or not 0<config.stat().st_size<=MAX_METADATA:
                            continue
                        obj=_json_file(config)
                        guid=obj.get("GUID")
                        record["nested_descriptors"].append({"name":config.relative_to(item).as_posix(),
                            "sha256":sha256(config.read_bytes()).hexdigest(),"guid":str(uuid.UUID(guid))})
                    except (OSError,ValueError,TypeError,AttributeError):
                        pass
                from .filmora_catalog_audio_visuals import inspect_audio_visual
                visual_recipe=inspect_audio_visual(item,record["name"])
                if visual_recipe is not None:
                    record["audio_visual_recipe"]=visual_recipe
                from .filmora_catalog_nested import inspect_nested
                recipe=inspect_nested(item,record["name"])
                if recipe is not None:
                    record["nested_recipe"]=recipe
            if kind in ("core-effect","service-effect","default-effect-normal","default-effect-advanced","video-merge") and item.is_dir():
                from .filmora_catalog_services import inspect_service
                recipe=inspect_service(item,kind,record["name"])
                if recipe is not None:
                    record["service_recipe"]=recipe
            if kind=="colour-curve" and item.is_dir():
                from .filmora_catalog_curves import inspect_curve
                recipe=inspect_curve(item,record["name"])
                if recipe is not None:
                    record["curve_recipe"]=recipe
            if kind=="colour-lut-preset" and item.is_dir():
                from .filmora_catalog_colour_presets import inspect_colour_preset
                recipe=inspect_colour_preset(item,record["name"])
                if recipe is not None:
                    record["colour_preset_recipe"]=recipe
            if kind=="audio-transition" and item.is_dir():
                from .filmora_catalog_audio_transitions import inspect_audio_transition
                recipe=inspect_audio_transition(item,record["name"])
                if recipe is not None:
                    record["audio_transition_recipe"]=recipe
            if kind in ("default-transition","mask-preset"):
                from .filmora_catalog_presets import inspect_default_transition,inspect_mask_preset
                inspect=inspect_default_transition if kind=="default-transition" else inspect_mask_preset
                recipe=inspect(item,record["name"])
                if recipe is not None:
                    record["preset_recipe"]=recipe
            if kind=="video-effect" and item.is_dir():
                from .filmora_catalog_lut import inspect_builtin_lut
                recipe=inspect_builtin_lut(item,record["name"])
                if recipe is not None:
                    record["asset_recipe"]=recipe
            if kind=="video-effect" and item.is_dir() and "asset_recipe" not in record:
                from .filmora_catalog_visual import inspect_visual_recipe
                recipe=inspect_visual_recipe(item,record["name"])
                if recipe is not None:
                    record["visual_recipe"]=recipe
            if kind=="video-effect" and item.is_dir() and not ("asset_recipe" in record or "visual_recipe" in record):
                from .filmora_catalog_controls import inspect_control_recipe
                recipe=inspect_control_recipe(item,record["name"])
                if recipe is not None:
                    record["control_recipe"]=recipe
            if kind=="colour-lut-file" and item.is_file() and item.suffix.casefold()==".cube":
                record["asset_recipe"]={"kind":"builtin-cube-lut","encoding":"cube-3d-red-fastest"}
            if kind in ("effect-plugin","core-effect","video-effect","video-transition","audio-transition") and item.is_dir():
                from .filmora_catalog_plugins import inspect_plugin
                recipe=inspect_plugin(item,kind,record["name"])
                if recipe is not None:
                    record["plugin_recipe"]=recipe
            if kind=="effect-plugin" and item.is_dir():
                from .filmora_colour_plugins import component_rows
                from .filmora_background_plugins import component_rows as background_rows
                from .filmora_utility_plugins import component_rows as utility_rows
                from .filmora_timeline_plugins import component_rows as timeline_rows
                from .filmora_common_plugins import component_rows as common_rows
                from .filmora_ai_plugins import component_rows as ai_rows
                from .filmora_aurora_plugin import component_rows as aurora_rows
                components=[*component_rows(item,app_root),*background_rows(item,app_root),*utility_rows(item,app_root),*timeline_rows(item,app_root),*common_rows(item,app_root),*ai_rows(item,app_root),*aurora_rows(item,app_root)]
                if components:
                    record["plugin_components"]=[c["key"] for c in components]
                    rows.extend(components)
            rows.append(record)
    return rows


def _resource_rows(profile_root):
    rows={}
    db=profile_root/"resInfo.db"
    if not db.is_file() or db.is_symlink():
        raise ValueError("Filmora resource catalogue database is missing")
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        for table,flag in (("onlineCloudResourceInfo","online_listed"),("cloudResourceInfo","cached_metadata")):
            count=conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            if count>MAX_ROWS:
                raise ValueError("Filmora catalogue exceeds bounded row limit")
            # Do not select res_info_json, URLs, secrets, account-specific
            # tables, or opaque resource bodies.
            for rid,slug,title,typ,sub in conn.execute(
                    f"SELECT res_id,res_slug,res_titles,res_type,res_sub_type FROM {table} WHERE res_is_custom=0"):
                rid,typ,sub=int(rid),int(typ),int(sub)
                key=f"resource:{typ}:{rid}"
                row=rows.setdefault(key,{"key":key,"kind":TYPE_GROUPS.get(typ,f"resource-type-{typ}"),
                    "resource_id":rid,"resource_type":typ,"resource_subtype":sub,
                    "slug":slug,"name":_title(title,slug),"online_listed":False,"cached_metadata":False,
                    "availability":"metadata-only"})
                if row["slug"]!=slug or row["resource_subtype"]!=sub:
                    row["identity_conflict"]=True
                row[flag]=True
    download=profile_root/"Download"/"Filmora"
    if download.is_dir() and not download.is_symlink():
        for category in sorted(download.iterdir()):
            if not category.is_dir() or category.is_symlink():
                continue
            for pkg in sorted(category.iterdir()):
                if not pkg.is_dir() or pkg.is_symlink() or not (pkg/"resinfo.json").is_file():
                    continue
                try:
                    obj=_json_file(pkg/"resinfo.json")
                    rid,typ=int(obj["id"]),int(obj["type"])
                    slug=obj["slug"]
                    if not isinstance(slug,str) or not slug:
                        raise ValueError("Invalid resource slug")
                    sub=obj.get("element_sub_type")
                    sub=0 if sub in (None,"") else int(sub)
                except (OSError,ValueError,TypeError,KeyError):
                    continue
                key=f"resource:{typ}:{rid}"
                row=rows.setdefault(key,{"key":key,"kind":TYPE_GROUPS.get(typ,f"resource-type-{typ}"),
                    "resource_id":rid,"resource_type":typ,"resource_subtype":sub,
                    "slug":slug,"name":_title(obj.get("titles"),slug),"online_listed":False,"cached_metadata":False,
                    "availability":"metadata-only"})
                if row["slug"]!=slug:
                    row["identity_conflict"]=True
                # A thumbnail or preview video alone is not a render payload.
                # Record local render data presence without reading media/shaders.
                data=any(p.is_dir() and not p.is_symlink() and any(p.iterdir()) for p in (pkg/"Data",pkg/"All"/"Data"))
                row.update(availability="downloaded-payload" if data else "downloaded-metadata",
                           local_package=str(pkg.relative_to(profile_root)).replace("\\","/"),
                           resource_version=str(obj.get("version") or "")[:64])
                if data:
                    from .filmora_downloaded_visual_plates import PLATES,inspect_visual_plate
                    if (typ,rid,slug) in PLATES:
                        for relative in ("Data","All/Data"):
                            recipe=inspect_visual_plate(pkg/relative,(typ,rid,slug))
                            if recipe is not None:
                                row["visual_plate_recipe"]={**recipe,"data_directory":relative}
                                break
                if data:
                    from .filmora_downloaded_titles import IDENTITIES as TITLE_IDENTITIES,inspect_title
                    if (typ,rid,slug) in TITLE_IDENTITIES:
                        for relative in ("Data","All/Data"):
                            recipe=inspect_title(pkg/relative,(typ,rid,slug))
                            if recipe is not None:
                                row["title_recipe"]={**recipe,"data_directory":relative}
                                break
                if typ==3 and data:
                    from .filmora_catalog_assets import inspect_aspect_overlay_recipe
                    for relative in ("Data","All/Data"):
                        recipe=inspect_aspect_overlay_recipe(pkg/relative)
                        if recipe is not None:
                            row["asset_recipe"]={**recipe,"data_directory":relative}
                            break
                if typ in (4,83) and data:
                    from .filmora_catalog_assets import inspect_asset_recipe
                    for relative in ("Data","All/Data"):
                        recipe=inspect_asset_recipe(pkg/relative)
                        if recipe is None and typ==83:
                            from .filmora_catalog_lut import inspect_downloaded_lut
                            recipe=inspect_downloaded_lut(pkg/relative)
                        if recipe is not None:
                            row["asset_recipe"]={**recipe,"data_directory":relative}
                            break
                if data:
                    from .filmora_downloaded_controls import IDENTITIES,inspect_downloaded_control
                    identity=(typ,rid,slug)
                    if identity in IDENTITIES:
                        for relative in ("Data","All/Data"):
                            recipe=inspect_downloaded_control(pkg/relative,identity)
                            if recipe is not None:
                                row["download_control_recipe"]={**recipe,"data_directory":relative}
                                break
                if data:
                    from .filmora_downloaded_sequence import IDENTITIES as SEQUENCE_IDENTITIES,inspect_sequence
                    if (typ,rid,slug) in SEQUENCE_IDENTITIES:
                        for relative in ("Data","All/Data"):
                            recipe=inspect_sequence(pkg/relative,(typ,rid,slug))
                            if recipe is not None:
                                row["download_sequence_recipe"]={**recipe,"data_directory":relative}
                                break
                if typ==28 and data:
                    from .filmora_catalog_motion import inspect_motion_recipe
                    for relative in ("Data","All/Data"):
                        recipe=inspect_motion_recipe(pkg/relative/"data.json",downloaded=True)
                        if recipe is not None:
                            row["motion_recipe"]={**recipe,"data_directory":relative}
                            break
    return list(rows.values())


def scan_installed_catalog(app_root,profile_root):
    """Full local and cached online inventory with no native imports/downloads."""
    app_root,profile_root=Path(app_root),Path(profile_root)
    version=_app_version(app_root)
    entries=sorted([*_builtin_groups(app_root),*_resource_rows(profile_root)],key=lambda r:r["key"])
    counts=Counter((row["kind"],row["availability"]) for row in entries)
    return {"schema":"framerudiments.filmora-installed-catalog.v1","filmora_version":version,
            "entries":entries,"count_by_kind":{kind:dict(sorted((status,n) for (k,status),n in counts.items() if k==kind))
                                               for kind in sorted({key[0] for key in counts})},
            "catalogue_scope":"installed resources and cached online listings; no downloads",
            "output_parity":"unverified"}


def resource_comparisons():
    """Extend, rather than duplicate, existing registered transition families."""
    from . import filmora_transitions as ft
    known={}
    def register(resource,style,*,needs_assets=False):
        known[(resource["id"],resource["name"])]=(style,"registered-comparison",needs_assets)
    register(ft.RESOURCE,"dissolve")
    for _,style,_,resource in ft.OPTICAL_RESOURCES.values():
        register(resource,style)
    for _,style,variants in ft.DMITRI_OPTICAL_RESOURCES.values():
        for _,_,resource in variants:
            register(resource,style)
    for style,variants in ft.EMBEDDED_TRANSITIONS.values():
        for _,_,resource in variants:
            register(resource,style)
    register(ft.VLOG_MASK_RESOURCE,"pinned_mask",needs_assets=True)
    register(ft.SFX_GLITCH_RESOURCE,"sfx_rgb_glitch",needs_assets=True)
    # Reuse the existing named style for the auxiliary-resource transition.
    register(ft.DATA_SIGNAL_RESOURCE,"signal_crack")
    for _,(rid,slug,_,style) in BUILTIN_TRANSITIONS.items():
        known.setdefault((rid,slug),(style,"catalog-identity-comparison",False))
    for identity,style in TRANSITION_COMPARISONS.items():
        known.setdefault(identity,(style,"not-observed",False))
    return known


def registered_effect_resources():
    from . import filmora_effects as fe, filmora_reactive_effects as fre
    return {(row[1],row[2]) for registry in
            (fe.IDENTITIES,fe.COMPACT_PARALLAX,fe.SUBJECT_OUTLINES,fe.ASSET_EFFECTS,fre.RESOURCES)
            for row in registry.values()} | set(fe.INLINE_RESOURCES.values())


def annotate_native_comparisons(report):
    """Native support is separate from actual WFP and reference-render evidence."""
    registered_effects=registered_effect_resources()
    from .filmora_catalog_effects import DOWNLOAD_COMPARISONS
    from .filmora_catalog_audio import AUDIO_COMPARISONS,STEREO_ONLY
    known=resource_comparisons()
    for row in report["entries"]:
        row["native_status"]="unmapped"
        if row.get("identity_conflict"):
            row["native_status"]="identity-conflict"
            continue
        identity=(row.get("resource_id"),row.get("slug"))
        match=known.get(identity)
        if match and row.get("resource_type") in (2,98):
            style,binding,assets=match
            row.update(native_status="requires-pinned-assets" if assets else "native-comparison",
                       native_kind="transition",native_style=style,
                       wfp_binding=binding,
                       output_parity="unverified")
        elif row.get("asset_recipe"):
            kind=row["asset_recipe"]["kind"]
            row.update(native_status="requires-local-asset-validation",
                       native_kind="pinned_overlay" if kind in ("paired-overlay","aspect-stacked-overlay") else "pinned_lut",
                       wfp_binding="registered-comparison" if identity in registered_effects else "not-observed",
                       output_parity="unverified")
        elif (row.get("resource_type")==28 and row.get("availability")=="downloaded-payload"
              and identity in SHADER_MOTION_COMPARISONS):
            row.update(native_status="native-comparison",native_kind="shader-motion-optical",
                       native_style=SHADER_MOTION_COMPARISONS[identity],wfp_binding="not-observed",output_parity="unverified")
        elif row.get("title_recipe"):
            rec=row["title_recipe"]
            row.update(native_status="reference-required" if rec["reference_required"] else "requires-local-title-template",
                       native_kind=rec["kind"],wfp_binding="not-observed",output_parity="unverified")
        elif row.get("visual_plate_recipe"):
            row.update(native_status="requires-local-visual-plate",native_kind="pinned_overlay",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("aurora_component_recipe"):
            row.update(native_status="requires-local-aurora-component-descriptor",native_kind="native-ordered-colour-component",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("ai_component_recipe"):
            rec=row["ai_component_recipe"]
            row.update(native_status="reference-required" if rec["reference_required"] else "requires-local-ai-component-descriptor",
                       native_kind="native-ai-matte-component",wfp_binding="not-observed",output_parity="unverified")
        elif row.get("common_component_recipe"):
            rec=row["common_component_recipe"]
            row.update(native_status="reference-required" if rec["reference_required"] else "requires-local-common-component-descriptor",
                       native_kind="native-common-component",wfp_binding="not-observed",output_parity="unverified")
        elif row.get("timeline_component_recipe"):
            rec=row["timeline_component_recipe"]
            row.update(native_status="reference-required" if rec["reference_required"] else "requires-local-timeline-component-descriptor",
                       native_kind="native-timeline-component",wfp_binding="not-observed",output_parity="unverified")
        elif row.get("utility_component_recipe"):
            row.update(native_status="requires-local-utility-component-descriptor",native_kind="native-utility-component",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("background_component_recipe"):
            rec=row["background_component_recipe"]
            row.update(native_status="reference-required" if rec["reference_required"] else "requires-local-background-component-descriptor",
                       native_kind="native-background-component",wfp_binding="not-observed",output_parity="unverified")
        elif row.get("colour_component_recipe"):
            row.update(native_status="requires-local-colour-component-descriptor",native_kind="native-colour-component",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("plugin_components"):
            row.update(native_status="inventory-container",native_kind="plugin-component-container",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("plugin_recipe"):
            mode=row["plugin_recipe"]["mode"]
            row.update(native_status="reference-required" if mode=="reference-required" else "requires-local-plugin-descriptor",
                       native_kind=mode,wfp_binding="not-observed",output_parity="unverified")
        elif row.get("download_sequence_recipe"):
            recipe=row["download_sequence_recipe"]
            boundary=recipe["comparison_scope"]=="external-ai-workflow-boundary"
            row.update(native_status="inventory-container" if boundary else "requires-local-download-sequence-descriptor",
                       native_kind=recipe["comparison_scope"],wfp_binding="not-observed",output_parity="unverified")
        elif row.get("download_control_recipe"):
            row.update(native_status="requires-local-download-control-descriptor",native_kind="downloaded-control-graph",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("audio_visual_recipe"):
            row.update(native_status="requires-local-audio-visual-descriptor",native_kind="audio-graph-band-visual",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("service_recipe",{}).get("comparison_scope") in ("path-workflow-stage","ai-workflow-boundary"):
            row.update(native_status="inventory-container",native_kind=row["service_recipe"]["comparison_scope"],wfp_binding="not-observed")
        elif row.get("service_recipe"):
            row.update(native_status="requires-local-service-descriptor",native_kind="installed-service-graph",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("curve_recipe"):
            row.update(native_status="requires-local-curve-descriptor",native_kind="native-cross-property-hsl-curve",
                       wfp_binding="registered-comparison",output_parity="unverified")
        elif (row["kind"]=="default-effect-advanced" and row["name"]=="CurveColor"
              or row["kind"]=="colour-curve" and row["name"] in ("main","internal","cc_yuv2rgb")):
            row.update(native_status="inventory-container",native_kind="curve-infrastructure",wfp_binding="not-observed")
        elif row.get("colour_preset_recipe"):
            row.update(native_status="requires-local-colour-preset-descriptor",native_kind="colour-preset-graph",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("audio_transition_recipe"):
            row.update(native_status="requires-local-audio-transition-descriptor",native_kind="audio-transition-graph",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("nested_recipe"):
            row.update(native_status="requires-local-nested-descriptor",native_kind="nested-graph-recipe",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("preset_recipe"):
            row.update(native_status="requires-local-preset-descriptor",native_kind="preset-graph-recipe",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row["kind"]=="video-effect" and row["name"]=="BaseFilter" and row["availability"]=="installed-builtin":
            row.update(native_status="inventory-container",native_kind="nested-effect-container",wfp_binding="not-observed")
        elif row.get("control_recipe"):
            row.update(native_status="requires-local-control-descriptor",native_kind="control-graph-recipe",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("visual_recipe"):
            row.update(native_status="requires-local-visual-descriptor",native_kind="visual-graph-recipe",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("animation_reference"):
            row.update(native_status="requires-local-animation-reference",native_kind="animation-reference",
                       wfp_binding="not-observed",output_parity="unverified")
        elif row.get("motion_recipe"):
            row.update(native_status="requires-local-motion-descriptor",
                       native_kind="geometry-animation",wfp_binding="not-observed",output_parity="unverified")
        elif identity in registered_effects and row.get("resource_type") not in (2,98,172):
            row.update(native_status="existing-wfp-candidate",wfp_binding="registered-comparison",output_parity="unverified")
        elif (row.get("resource_type"),row.get("resource_id"),row.get("slug")) in DOWNLOAD_COMPARISONS:
            domain,modes=DOWNLOAD_COMPARISONS[(row["resource_type"],row["resource_id"],row["slug"])]
            if domain=="matte":
                row.update(native_status="requires-source-matte",native_kind="matte-optical-chain",native_chain=list(modes))
            elif domain=="reactive":
                row.update(native_status="requires-programme-audio",native_kind="reactive-optical-chain",native_chain=list(modes))
            else:
                row.update(native_status="native-comparison",native_kind="optical-chain",native_chain=list(modes))
            row.update(wfp_binding="not-observed",output_parity="unverified")
        elif row["kind"]=="video-merge" and row["name"]=="MaskBlend" and row["availability"]=="installed-builtin":
            if any(d.get("guid")=="9ae1a39b-cf3c-4f62-8eb7-e1b5925a2be7" for d in row["descriptors"]):
                row.update(native_status="requires-mask-input",native_kind="matte",wfp_binding="not-observed")
        elif row["kind"]=="video-transition" and row["availability"]=="installed-builtin":
            # Confirm exact descriptor GUID where registered. Missing GUID
            # remains a separately labelled name-based direct preview.
            descriptors={d.get("guid") for d in row["descriptors"]}
            verified=next((v[3] for guid,v in BUILTIN_TRANSITIONS.items()
                           if str(uuid.UUID(guid)) in descriptors and v[2]==row["name"]),None)
            style=verified or BUILTIN_TRANSITION_NAMES.get(row["name"])
            if style:
                row.update(native_status="native-comparison",native_kind="transition",native_style=style,
                           wfp_binding="catalog-identity-comparison" if verified else "not-observed",output_parity="unverified")
            elif row["name"]=="MaskBlend":
                row.update(native_status="requires-mask-input",native_kind="matte",wfp_binding="not-observed")
        elif row["kind"]=="video-effect" and row["name"] in BUILTIN_VIDEO_OPTICS:
            row.update(native_status="native-comparison",native_kind="optical",
                       native_style=BUILTIN_VIDEO_OPTICS[row["name"]],wfp_binding="not-observed",output_parity="unverified")
        elif row["kind"]=="video-effect" and row["name"] in BUILTIN_VIDEO_CHAINS:
            row.update(native_status="native-comparison",native_kind="optical-chain",
                       native_chain=list(BUILTIN_VIDEO_CHAINS[row["name"]]),wfp_binding="not-observed",output_parity="unverified")
        elif row["kind"]=="audio-effect" and row["name"] in BUILTIN_AUDIO:
            row.update(native_status="native-comparison",native_kind="audio-dag",
                       native_chain=list(BUILTIN_AUDIO[row["name"]]),wfp_binding="not-observed",output_parity="unverified")
        elif row["kind"]=="audio-effect" and row["name"] in AUDIO_COMPARISONS:
            row.update(native_status="native-comparison",native_kind="audio-dag-recipe",
                       stereo_required=row["name"] in STEREO_ONLY,
                       explicit_clip_branches_required=row["name"]=="audio_ducking",wfp_binding="not-observed",output_parity="unverified")
        elif (row["kind"],row["name"]) in BUILTIN_OPTICS:
            row.update(native_status="native-comparison",native_kind="optical",
                       native_style=BUILTIN_OPTICS[(row["kind"],row["name"])],
                       wfp_binding="not-observed",output_parity="unverified")
    coverage=defaultdict(Counter)
    for row in report["entries"]:
        coverage[row["kind"]][row["native_status"]]+=1
    report["native_coverage"]={kind:dict(sorted(counts.items())) for kind,counts in sorted(coverage.items())}
    return report


def catalog_preview_graph(report,key,progress=.5,*,profile_root=None,install_root=None,
                          sample_rate=48000,source_matte=False,duration_beats=None,
                          duration_seconds=None,start_beat=0,canvas=(1920,1080),audio_channels=2,bpm=None,visual_controls=None):
    """Generate a native EffectGraph, not a separate execution system."""
    candidates=[row for row in report.get("entries",[]) if row.get("key")==key]
    if len(candidates)!=1 or candidates[0].get("native_status") not in ("native-comparison","requires-local-asset-validation","requires-source-matte","requires-programme-audio","requires-local-motion-descriptor","requires-local-animation-reference","requires-local-visual-descriptor","requires-local-control-descriptor","requires-local-preset-descriptor","requires-mask-input","requires-local-nested-descriptor","requires-local-audio-transition-descriptor","requires-local-colour-preset-descriptor","requires-local-service-descriptor","requires-local-audio-visual-descriptor","requires-local-curve-descriptor","requires-local-download-control-descriptor","requires-local-download-sequence-descriptor","requires-local-plugin-descriptor","requires-local-colour-component-descriptor","requires-local-background-component-descriptor","requires-local-utility-component-descriptor","requires-local-timeline-component-descriptor","requires-local-common-component-descriptor","requires-local-ai-component-descriptor","requires-local-aurora-component-descriptor","requires-local-visual-plate","requires-local-title-template"):
        raise ValueError("No asset-independent native catalogue comparison is registered")
    row=candidates[0]
    if type(progress) not in (int,float) or not 0<=progress<=1:
        raise ValueError("Native catalogue preview progress must be in [0,1]")
    if row.get("native_status")=="requires-local-title-template":
        from .filmora_downloaded_titles import title_layer
        return title_layer(row,profile_root,visual_controls)
    if row.get("native_status")=="requires-local-visual-plate":
        from .filmora_downloaded_visual_plates import visual_plate_graph
        return visual_plate_graph(row,profile_root,progress,visual_controls)
    if row.get("native_status")=="requires-local-aurora-component-descriptor":
        from .filmora_aurora_plugin import aurora_graph
        return aurora_graph(row,install_root,visual_controls)
    if row.get("native_status")=="requires-local-ai-component-descriptor":
        from .filmora_ai_plugins import ai_graph
        return ai_graph(row,install_root,visual_controls,source_matte)
    if row.get("native_status")=="requires-local-common-component-descriptor":
        from .filmora_common_plugins import common_graph
        return common_graph(row,install_root,visual_controls,source_matte)
    if row.get("native_status")=="requires-local-timeline-component-descriptor":
        from .filmora_timeline_plugins import timeline_graph
        return timeline_graph(row,install_root,visual_controls)
    if row.get("native_status")=="requires-local-utility-component-descriptor":
        from .filmora_utility_plugins import utility_graph
        return utility_graph(row,install_root,canvas,visual_controls,source_matte)
    if row.get("native_status")=="requires-local-background-component-descriptor":
        from .filmora_background_plugins import background_graph
        return background_graph(row,install_root,visual_controls)
    if row.get("native_status")=="requires-local-colour-component-descriptor":
        from .filmora_colour_plugins import colour_component_graph
        return colour_component_graph(row,install_root,visual_controls)
    if row.get("native_status")=="requires-local-plugin-descriptor":
        from .filmora_catalog_plugins import plugin_graph
        return plugin_graph(row,install_root,progress,visual_controls,source_matte)
    if row.get("native_status")=="requires-local-download-sequence-descriptor":
        from .filmora_downloaded_sequence import sequence_graph
        return sequence_graph(row,profile_root,progress,visual_controls)
    if row.get("native_status")=="requires-local-download-control-descriptor":
        from .filmora_downloaded_controls import downloaded_control_graph
        return downloaded_control_graph(row,profile_root,visual_controls,progress=progress,canvas=canvas,source_matte=source_matte)
    if row.get("native_status")=="requires-local-audio-visual-descriptor":
        from .filmora_catalog_audio_visuals import visual_plan
        return visual_plan(row,install_root=install_root,rate=sample_rate,channels=audio_channels,canvas=canvas,source_matte=source_matte,visual_controls=visual_controls)
    if row.get("native_status")=="requires-local-curve-descriptor":
        from .filmora_catalog_curves import curve_graph
        return curve_graph(row,install_root=install_root,visual_controls=visual_controls)
    if row.get("native_status")=="requires-local-service-descriptor":
        from .filmora_catalog_services import service_graph
        return service_graph(row,install_root=install_root,source_matte=source_matte,canvas=canvas,rate=sample_rate,
                             channels=audio_channels,bpm=bpm,start_beat=start_beat,duration_beats=duration_beats,
                             duration_seconds=duration_seconds,visual_controls=visual_controls)
    if row.get("native_status")=="requires-local-colour-preset-descriptor":
        from .filmora_catalog_colour_presets import colour_preset_graph
        return colour_preset_graph(row,install_root=install_root)
    if row.get("native_status")=="requires-local-audio-transition-descriptor":
        from .filmora_catalog_audio_transitions import transition_graph
        return transition_graph(row,install_root=install_root,rate=sample_rate,channels=audio_channels,bpm=bpm,
                                start_beat=start_beat,duration_beats=duration_beats,duration_seconds=duration_seconds)
    if row.get("native_status")=="requires-local-nested-descriptor":
        from .filmora_catalog_nested import nested_graph
        return nested_graph(row,progress,install_root=install_root,canvas=canvas,source_matte=source_matte,visual_controls=visual_controls)
    if row.get("native_status")=="requires-local-preset-descriptor":
        if visual_controls is not None:
            raise ValueError("Selected preset uses its observed native defaults")
        from .filmora_catalog_presets import preset_graph
        return preset_graph(row,progress,install_root=install_root,source_matte=source_matte)
    if row.get("native_status")=="requires-mask-input":
        if not source_matte:
            raise ValueError("Explicit source matte required for mask transition")
        return {"nodes":[{"id":"a","type":"source"},{"id":"b","type":"source"},
                         {"id":"source-matte","type":"source"},
                         {"id":"result","type":"transition","inputs":["a","b","source-matte"],
                          "transition_style":"matte","matte_channel":"luminance","progress":progress}],"output":"result"}
    if row.get("native_status")=="requires-local-control-descriptor":
        from .filmora_catalog_controls import control_graph
        return control_graph(row,install_root=install_root,source_matte=source_matte,canvas=canvas,controls=visual_controls)
    if visual_controls is not None and not (row.get("native_status")=="requires-local-asset-validation"
            and row.get("asset_recipe",{}).get("blend")=="explicit"):
        raise ValueError("Selected catalogue comparison has no installed visual control binding")
    if row.get("native_status")=="requires-local-visual-descriptor":
        from .filmora_catalog_visual import visual_graph
        return visual_graph(row,progress,install_root=install_root,source_matte=source_matte,canvas=canvas)
    if row.get("native_status")=="requires-local-animation-reference":
        from .filmora_catalog_animation import reference_preview
        return reference_preview(row,progress,install_root=install_root,canvas=canvas,duration_beats=duration_beats,
                                 duration_seconds=duration_seconds,start_beat=start_beat)
    if row.get("native_status")=="requires-local-motion-descriptor":
        from .filmora_catalog_motion import motion_plan
        return motion_plan(row,install_root=install_root,profile_root=profile_root,canvas=canvas,
                           duration_beats=duration_beats,duration_seconds=duration_seconds,start_beat=start_beat)
    if row.get("native_status")=="requires-local-asset-validation":
        if row["asset_recipe"]["kind"] in ("builtin-filter-lut","downloaded-filter-lut"):
            from .filmora_catalog_lut import builtin_lut_graph
            return builtin_lut_graph(row,install_root,profile_root)
        from .filmora_catalog_assets import native_asset_node
        node=native_asset_node(row,progress,profile_root=profile_root,install_root=install_root,visual_controls=visual_controls,canvas=canvas)
        return {"nodes":[{"id":"a","type":"source"},node],"output":"result"}
    if row["native_kind"]=="shader-motion-optical":
        style=SHADER_MOTION_COMPARISONS.get((row.get("resource_id"),row.get("slug")))
        if style!=row.get("native_style"):
            raise ValueError("Unknown shader motion comparison")
        return {"nodes":[{"id":"a","type":"source"},
                         {"id":"result","type":"optical","inputs":["a"],"optic":style,
                          "optic_phase":progress,"optic_amount":0 if progress==1 else 1}],"output":"result"}
    if row["native_kind"]=="transition":
        from .. import optics
        from ..effect_graph_transition_geometry import GEOMETRIC_STYLES
        style=row["native_style"]
        if style not in optics.JOINS|GEOMETRIC_STYLES|{"dissolve","wipe","radial","coverage_morph"}:
            raise ValueError("Catalogue comparison does not use a known native transition")
        return {"nodes":[{"id":"a","type":"source"},{"id":"b","type":"source"},
                         {"id":"result","type":"transition","inputs":["a","b"],"transition_style":style,
                          "progress":progress}],"output":"result"}
    if row["native_kind"]=="audio-dag-recipe":
        from .filmora_catalog_audio import audio_comparison_graph
        return audio_comparison_graph(row["name"],sample_rate,audio_channels,bpm=bpm,start_beat=start_beat,
                                      duration_beats=duration_beats,duration_seconds=duration_seconds)
    if row["native_kind"]=="audio-dag":
        from ..audio_effect_graph import SCHEMA
        stages=BUILTIN_AUDIO.get(row["name"])
        if stages is None or list(stages)!=row.get("native_chain"):
            raise ValueError("Unknown catalogue audio chain")
        nodes=[]
        prior="input"
        for index,stage in enumerate(stages):
            uid=f"effect-{index}"
            nodes.append({"id":uid,"inputs":[prior],**stage})
            prior=uid
        return {"schema":SCHEMA,"nodes":nodes,"output":prior}
    from .. import optics
    from .filmora_catalog_effects import DOWNLOAD_COMPARISONS
    kind=row["native_kind"]
    modes=row.get("native_chain") if kind in ("optical-chain","matte-optical-chain","reactive-optical-chain") else [row["native_style"]]
    if kind in ("optical-chain","matte-optical-chain","reactive-optical-chain"):
        match=DOWNLOAD_COMPARISONS.get((row.get("resource_type"),row.get("resource_id"),row.get("slug")))
        expected_domain={"optical-chain":"optical","matte-optical-chain":"matte","reactive-optical-chain":"reactive"}[kind]
        if (match!=(expected_domain,tuple(modes)) and
                not (kind=="optical-chain" and tuple(modes)==BUILTIN_VIDEO_CHAINS.get(row["name"]))):
            raise ValueError("Unknown catalogue optical chain")
    if not modes or any(style not in optics.MODES for style in modes):
        raise ValueError("Unknown catalogue optical operator")
    if kind=="reactive-optical-chain":
        # Use the owning audio/clip effect DAG binding already supported by
        # Filmora imports. No synthetic timing or pre-baked sound.
        from .filmora_reactive_effects import programme_graph,_audio_drive
        from ..clip_optics import validate_clip_optics
        if type(sample_rate) is not int or not 1<=sample_rate<=192000:
            raise ValueError("Invalid catalogue audio sample rate")
        from ..clip_optics import TEMPORAL_MODES
        stages=[]
        for mode in modes:
            if mode=="rgb_split":
                controls={"optic_spread":[0,.06]}
            elif mode=="phase_shake":
                controls={"optic_y":[0,.03]} if row["resource_id"]==30832886 else {"optic_x":[0,.03],"optic_y":[0,.02]}
            else:
                controls={"optic_amount":[0,1]}
            stage={"optic":mode,**{name:bounds[0] for name,bounds in controls.items()},
                   "audio_drive":_audio_drive(None,controls)}
            if mode in TEMPORAL_MODES:
                stage["phase_clock"]="clip"
            stages.append(stage)
        validate_clip_optics(stages,(1920,1080))
        return {"kind":"native-audio-linked-clip-optics","audio_effect_graph":programme_graph(sample_rate),
                "clip_optics":stages,"output_parity":"unverified"}
    nodes=[{"id":"a","type":"source"}]
    prior="a"
    if kind=="matte-optical-chain":
        if not source_matte:
            raise ValueError("Explicit source matte required for subject comparison")
        nodes.extend([{"id":"source-matte","type":"source"},
                      {"id":"subject","type":"matte","inputs":["a","source-matte"],"matte_channel":"luminance"}])
        prior="subject"
    for index,style in enumerate(modes):
        uid=f"effect-{index}"
        nodes.append({"id":uid,"type":"optical","inputs":[prior],"optic":style})
        prior=uid
    return {"nodes":nodes,"output":prior}
