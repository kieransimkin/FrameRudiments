"""CommonFx component inventory and explicit native graph comparisons."""
from hashlib import sha256
from pathlib import Path

from ..effect_graph import EffectGraph
from ..effect_graph_blend import COMPOSITE_MODES
from ..io import number, parse_json
from .filmora_catalog_assets import MAX_DESCRIPTOR, _relative_file, _within

# Exact descriptor identities from the installed 15.7.20.21613 inventory.
COMPONENTS = {
    "AlphaVideo/AlphaVideo.conf": ("1FBC4CBC-D7A4-47DB-8A11-ED37E89C6D1B", "ff9e0ee6598a5d8cdc25da0f940169649e8e6cf9f45d3a97509042194942844b"),
    "ARMakeUpEmpty/Data/ARMakeUpEmpty.conf": ("D0E4871F-4223-418E-9A6B-31FBF91F4AF5", "ad5089945a3a3122db2c5e0268ee6bee57d734ab23355cbf59150ef119cee13c"),
    "BrushShapeBlend/brush_shape_blend.conf": ("7C6F0939-3EF3-4FD9-8F91-8C58FBBF5128", "9a4ac5ca139aa6c13186506f12c63a71348451d70507777e6ac8b3650497b055"),
    "CircleHighlight/CircleHighlight.conf": ("AA82D502-0B8D-4BEC-B553-CD33A9C71C6E", "abc72fcac09b7cc9de71a0b1fa6bd15a3cb5d28c531b862c701a2d123d72a77e"),
    "ColorOverlay/ColorOverlay.conf": ("848E2632-B967-4552-9821-83FB71753A18", "1408681a33145ddbcb0f721d824532d8ed7003e36bb52cb0f6c8b76df9e24186"),
    "ColorWarper/colorwarper.conf": ("C10E027A-9E2A-414A-B344-B993A3E7D3DA", "06014be9cea83f5e35c34b156478817094ad09acb7c8b90067339cc93d99a79d"),
    "ColorWheel/Data/ColorWheel.conf": ("5C720A04-AC9C-4DF3-811D-EDB3C1B0D14A", "5fb29c4c4aa68291ca98ecc51a7e81650a993f888bb477f90dd24125c131e033"),
    "CompareView/CompareView.conf": ("8F434A04-B338-4B9C-B23D-DFD10CA1220E", "491f8e2ac4704982884c6478a958e6c73d25a33db10510ffea627c91c355ac56"),
    "CurveColor/cc_hue2hue/cc_hue2hue.conf": ("BA04D9DE-9939-434A-9180-A7D7BCCCDB8B", "bc0528836dcdaabbb18f8345208f8c0b36aec9dcd26b96393c96acef2d1e9b1a"),
    "CurveColor/cc_hue2lum/cc_hue2lum.conf": ("8017295A-2EFB-4D39-B4CE-9A5C6110C452", "5133eabd955ae09c9eaadde2df7de591cc2b5f6a0fe6d332f96ffceae25af8b7"),
    "CurveColor/cc_hue2sat/cc_hue2sat.conf": ("EBB03609-7B60-4959-A598-5ABBBC3AADDC", "45d3fd087d84b0f3714054a8040d0c97f0fcb1fedd8a7b02a866e91cab72feb9"),
    "CurveColor/cc_lum2sat/cc_lum2sat.conf": ("2996B7E9-E4B4-4CB8-848E-232C2EA8E6B9", "0bd662c5ce65bee94816419097e48f5d45baf8c7bf8489a9d83fd5ddf3070d49"),
    "CurveColor/cc_sat2lum/cc_sat2lum.conf": ("DF200A7E-8A4E-45F3-867A-A473481BD7E3", "c456b2604ac539749f3134b3024e840076659ed8dd287fe4fd899352cfac9f4c"),
    "CurveColor/cc_sat2sat/cc_sat2sat.conf": ("9DDD643A-AD41-443D-B118-5D5F36BD549B", "503433962dcb848b3c9cfda620354d75b4ef6c3f54a27b76ca5701a474aac27e"),
    "CurveColor/cc_yuv2rgb/yuv2rgb.conf": ("2E5FA9BE-6DA3-47E4-B763-75112EF472BF", "c5fefe2b732f8e276e92deae0f50eb71d4e216badd8ee8894c032cacc01c2e58"),
    "CurveColor/internal/internal.conf": ("ACC775D5-4E8B-4503-84CE-BF589F499F59", "db5931bcc63dd6cb846c927dd496ab73fdca35435e99c0b4e243fa21a2f2285a"),
    "Face Beautify/Data/Face Beautify.conf": ("415A32B9-C37E-4129-B22E-1E1CDE7E4DE0", "768f5c13c3d57e5a5740fc1810dae8c01d82434ca2de8198217cd7b662f60391"),
    "Face Beautify Camera/Data/Face Beautify Camera.conf": ("E1842804-B3D1-4673-8FB7-3A2983535A33", "6f5e6c970cf34e1a71c3962cbd8c0c7823341ea043d2c31490b270e53ce05a96"),
    "FaceAllBeautyCPP/Data/FaceAllBeauty.conf": ("7FDD5EBF-4980-452B-9575-F3A6F44620CE", "c7975a9ae60194a6f8c07e48254c31865a721d2bddde054bcd0795e9c0f09333"),
    "FaceBeauty/Data/FaceBeauty.conf": ("0252B095-6200-4D5D-A77C-59624C2D45AA", "a9823cbcd0fa8ae6626b2da421b44804a030bffc0c91ba351c5c6f67eb82781d"),
    "FaceBlushCPP/Data/Face Blush.conf": ("5EBD4DC9-DBFF-4ADA-AD2B-37741909BC8D", "32b1ff211930618fd87d671affcc8ffcbf6db3027cd3d9c48fee5cdf4b180351"),
    "FaceEyeBrowEffectCPP/Data/FaceEyeBrowEffect.conf": ("C85CE972-DAAC-4F4A-8D89-9220FAF22725", "84b2b0ba721015524e9f27dd3c22b9e5a4644884824339bfd5539ed1603f0889"),
    "FaceEyeMakeupEffectCPP/Data/FaceEyeMakeupEffect.conf": ("96F3C70B-4191-34A9-DDE4-D63717FDC7F5", "2fd7cffc92cc3c6b0c85ef146b8da0774bc0f437ae797dbfa49f6dd928d16f89"),
    "FaceEyeshadowEffectCPP/Data/FaceEyeEyeshadowEffect.conf": ("A3D9B02C-FFBF-495D-8E08-B7881CA4162F", "f301bf5ab320410bd3d194ba02b9cff4ef21dee2d41199f19399a9fa9bf166bc"),
    "FaceLipEffectCPP/Data/FaceLipEffect.conf": ("11421C53-9CB6-A197-6C5B-135E4D2C5DF9", "e1322de7d76902d2039b109230678c5063d0ed0bd4fc13b39f5579c6c9f6ab3a"),
    "FacePouchCPP/Data/FacePouchCPP.conf": ("8A279DFC-710F-A872-C090-BB3B47133A08", "f2339230773688d858e213eccce483a104f12fc35250bd4d0606614856a5bf0e"),
    "FacePupilEffectCPP/Data/FacePupilEffect.conf": ("FC254C4E-CA6C-D026-D527-D4493FE1FCE8", "2ae5fb373fbbf43a788ed8607c1f09f59268f910585fa91d45cd1285502c3ea8"),
    "FaceTeethWhiten280/Data/FaceTeethWhiten 280.conf": ("47A3A79B-A860-F80E-E76F-A17D8608FE6E", "6d8179f2ed7802e3ae8eb59ef618c117fc2ec8dab523275c13f4e6d97cf69976"),
    "FaceTeethWhitenCPP/Data/FaceTeethWhitenCPP.conf": ("44C8B25B-5966-835E-CA8F-1024C0B191DF", "a381ff3c968cdd964d3eacb83e867891c31046717b2afac9a5bb4d01ab3878a0"),
    "FaceWrinkle Removal CPP/Data/FaceWrinkle Removal CPP.conf": ("9F786AEF-0413-E7F2-9BAE-9A4E779ECEF7", "0c643753b99299a3aa92bb5fe5247931defca13d514e29d3d54ed488e03675ce"),
    "GX_Beautify/Data/GX_Beautify.conf": ("E3D47645-4302-4AE0-8308-4893788FE8DF", "d417c5e085b353c7a4cda77b918da7a97b452742faec63308fca3c1bfc490bf4"),
    "HDRColor/internal/hdrcolor.conf": ("A83DCCF5-6930-4C06-81BF-ED4BD55611A6", "a7636ccd3462a177b5ecdcc4fd862cae74ff381f14565de5eef4f5e35c567859"),
    "HSL/HSL.conf": ("54DD9E35-EBB6-4664-87B6-1C64432F389B", "d4ba1e664e6e8e6e9697905f828054853c87f89a96c34607039292a116ad62ae"),
    "MatchColor/colortransfer.conf": ("718F5DC3-D828-48BF-B7CF-135474EF64A4", "466cabfd964de76c2890d1329fd04a5fecc7b496a26dbd5d734f3cea331d9a19"),
    "MatchColorV2/colortransferV2.conf": ("779373A8-DBFA-41CD-BD17-741C46015D49", "6aaff63c266bda92def2c1047a491aa325e02485b7d2053efd102e772488ebed"),
    "PaperPaste/Data/PaperPaste.conf": ("56A91214-616D-4C81-B857-EDC89D770CC2", "46006c0e5ac502563814ea2da85e1a3390cd8fc7ffc9f7a12a41ae71b3e327e2"),
    "pixelRotate/Data/pixelRotate.conf": ("0743305A-C7AA-4B95-AAB8-93493691B436", "351d052e1bc622819f5a3f7a1536e0985901105c670bfe01e3ca34d08e0db1c8"),
    "resizeblur/resizeBlur.conf": ("7B6F1C49-291F-4C1F-A754-172ADD788C30", "4b7c8e2c9a9693b3137d5fc0d097f8377be07972744407cb8b0867332cf87aee"),
    "rgbcurve/rgbcurve.conf": ("0FDB786D-A9A9-4ED7-9964-AC6954FB441A", "3eb7528f9ca50d722e24b3941b8bd2af07dd246d453e6e108a406a37c2df7e81"),
    "RGBMixer/RGBMixer.conf": ("A91E62AA-76D8-4B4D-9746-0B8651439CC5", "06733288cea27f13de0bea4a9beecf711106d365f901d59f345585ac878e5ec8"),
    "Rings/Rings.conf": ("737F8965-7D66-4670-83E8-C470A7B2AED1", "cd8798de73a539e241603a3f02c40ba6447dcbc4e821ebb89cce3b62f1e3acf7"),
    "Scope/scope.conf": ("B45C2DEB-9A4A-4BF0-8DDE-A7F70BFD5275", "73099fb992852f0e23d8b4fe203a4d649ec8383be13bb6f3b72d4aa8d6596c84"),
    "Sharpen/Data/Sharpen.conf": ("616D7BAC-39DB-415A-9EEA-798678A43617", "8982405c66e6759fbf9b619e71fbfa65a123664a188556f746ccb4f3d82cd7a2"),
    "ToneMapToSelectColor/ToneMapToSelectColor.conf": ("EB853DFE-6038-4F5D-A56A-FC42BD8EB4EF", "c8e717ce55b2fca027492978253e6d024b00104ecee77e465df3ce59c09271af"),
}
HUE_COMPONENTS = {
    "cc_hue2hue": "hue_hue", "cc_hue2sat": "hue_sat", "cc_hue2lum": "hue_lum",
    "cc_lum2sat": "lum_sat", "cc_sat2sat": "sat_sat", "cc_sat2lum": "sat_lum",
}
NATIVE = {"AlphaVideo", "BrushShapeBlend", "ColorOverlay", "ColorWheel", "HSL",
          "PaperPaste", "pixelRotate", "rgbcurve", "Sharpen", *HUE_COMPONENTS}


def component_name(rel):
    parts = Path(rel).parts
    return parts[1] if parts[0] == "CurveColor" else parts[0]


def inspect_common(folder, rel):
    try:
        guid, expected_hash = COMPONENTS[rel]
        path = Path(rel)
        f = _relative_file(_within(folder, path.parent.as_posix()), path.name, {".conf"})
        if not 0 < f.stat().st_size <= MAX_DESCRIPTOR:
            return None
        raw = f.read_bytes()
        digest = sha256(raw).hexdigest()
        if digest != expected_hash:
            return None
        doc = parse_json(raw.decode("utf-8-sig"))
        if doc["GUID"] != guid:
            return None
        controls = {}
        for p in doc.get("PARAMS", []):
            k = p["NAME"]
            if k in controls:
                return None
            if p["TYPE"] == "string":
                controls[k] = {"type": "opaque-string"}
            else:
                number(p["DEFAULT"], k, minimum=p["MIN"], maximum=p["MAX"])
                controls[k] = {"type": p["TYPE"], "default": p["DEFAULT"], "min": p["MIN"], "max": p["MAX"]}
        name = component_name(rel)
        return {"component": name, "descriptor": rel, "guid": guid, "descriptor_sha256": digest,
                "controls": controls, "reference_required": name not in NATIVE}
    except (KeyError, TypeError, ValueError, OSError, AttributeError):
        return None


def component_rows(item, app_root):
    if item.name != "CommonFx":
        return
    for rel in COMPONENTS:
        rec = inspect_common(item, rel)
        if rec:
            yield {"key": f"builtin:effect-plugin-component:CommonFx:{rec['component']}",
                   "kind": "effect-plugin-component", "name": f"CommonFx: {rec['component']}",
                   "availability": "installed-builtin", "location": item.relative_to(app_root).as_posix(),
                   "descriptors": [], "common_component_recipe": rec}


def common_graph(row, install_root, controls, source_matte):
    rec = row["common_component_recipe"]
    if inspect_common(_within(install_root, row["location"]), rec["descriptor"]) != rec:
        raise ValueError("Installed CommonFx descriptor changed")
    name = rec["component"]
    if rec["reference_required"]:
        raise ValueError("CommonFx component requires a reference output")
    if not isinstance(controls, dict):
        raise ValueError("Explicit native CommonFx controls required")
    nodes = [{"id": "a", "type": "source"}]
    fx = {"id": "effect", "inputs": ["a"]}

    def require(names):
        if set(controls) != set(names):
            raise ValueError("Explicit native CommonFx controls required; vendor units or enums unverified")

    def optic(mode, **params):
        fx.update(type="optical", optic=mode, **{"optic_" + k: v for k, v in params.items()})

    if name == "AlphaVideo":
        require({"matte_channel", "invert"})
        if not source_matte or controls["matte_channel"] not in ("alpha", "luminance") or type(controls["invert"]) is not bool:
            raise ValueError("Explicit source matte and native channel required")
        nodes.append({"id": "source-matte", "type": "source"})
        fx.update(type="matte", inputs=["a", "source-matte"], matte_channel=controls["matte_channel"],
                  invert=controls["invert"])
    elif name == "PaperPaste":
        require({"native_mode", "native_opacity"})
        if controls["native_mode"] not in COMPOSITE_MODES:
            raise ValueError("Explicit native paper blend mode required")
        nodes.append({"id": "paper", "type": "source",
                      "opacity": number(controls["native_opacity"], "paper opacity", minimum=0, maximum=1)})
        fx.update(type="composite", inputs=["a", "paper"], mode=controls["native_mode"])
    elif name in ("ColorOverlay", "BrushShapeBlend"):
        if name == "ColorOverlay":
            require({"native_color", "native_strength"})
            fx.update(type="layer_style", style_type="color_overlay", style_color=controls["native_color"],
                      style_strength=controls["native_strength"])
        else:
            require({"native_stops", "native_angle", "native_strength"})
            fx.update(type="layer_style", style_type="gradient_overlay", gradient_stops=controls["native_stops"],
                      gradient_angle=controls["native_angle"], style_strength=controls["native_strength"])
    elif name == "ColorWheel":
        require({"native_wheels"})
        optic("color_wheels", color_wheels=controls["native_wheels"], amount=1)
    elif name == "HSL":
        require({"native_hsl"})
        from ..color_correction import validate_color_correction
        from .filmora_color import SELECTIVE_SLIDERS
        values = controls["native_hsl"]
        if not isinstance(values, dict) or not values or set(values) - set(SELECTIVE_SLIDERS.values()):
            raise ValueError("Named native selective HSL controls required")
        optic("color_correction", amount=1, **validate_color_correction(values))
    elif name in HUE_COMPONENTS:
        require({"native_curve", "native_offset"})
        optic("hue_curves", amount=1, hue_curves={"channels": {
            HUE_COMPONENTS[name]: {"offset": controls["native_offset"], "curve": controls["native_curve"]}}})
    elif name == "rgbcurve":
        require({"native_curves"})
        optic("tone_curves", amount=1, curves=controls["native_curves"])
    elif name == "pixelRotate":
        require({"native_angle"})
        if controls["native_angle"] not in (0, 90, 180, 270):
            raise ValueError("Explicit native quarter-turn angle required")
        optic("transform", angle=controls["native_angle"])
    elif name == "Sharpen":
        require({"native_sharpness"})
        optic("sharpen", amount=1, sharpness=controls["native_sharpness"])
    else:
        raise ValueError("No native CommonFx comparison registered")
    nodes.append(fx)
    graph = {"nodes": nodes, "output": "effect"}
    EffectGraph(graph)
    return graph
