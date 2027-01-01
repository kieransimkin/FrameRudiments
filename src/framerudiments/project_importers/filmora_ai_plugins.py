"""Installed AiEffect descriptors and native, explicitly supplied segmentation comparisons."""
from pathlib import Path

from ..effect_graph import EffectGraph
from ..io import number
from .filmora_catalog_assets import _within
from .filmora_pinned_components import inspect_pinned_component

COMPONENTS = {
    "BaseVideoLight/Data/BaseVideoLight.conf": ("53213176-13B3-4306-A337-69402DC748AC", "8fe5a951c449b9dfd68c332e2b8e6c293ca342d054a4451beb48861fd60172a0"),
    "BlackWiperSegmentaion/Data/BlackWiperSegmentaion.conf": ("EF1C5CED-F4A5-4625-9ABC-155CC0F21CB9", "dffc69c7f298a7c7db452bbc55a5170fae3791b0703d28ad00360542fe98eb9f"),
    "BodySegmentation/Data/BodySegmentation.conf": ("EE6BC05B-DD9B-4154-9E03-00740D1CA060", "e21625f59a7fb665ed406a00ad3ee03bf26cff929fa34c3a162aab7b9d559a6c"),
    "CatDogSegment/Data/CatDogSegment.conf": ("D9502272-D7D1-46F8-83CC-61E4AB798B1F", "7f5bea98d00146ece8a54d7a0b5d47e13766355d7fc5331b81470264465d3269"),
    "Cover_RemoveBG/Data/CoverBGRemove.conf": ("ED7AF4EC-34B3-4FC9-8137-772CF0519A47", "5ea47e6bdc95067dbd235e7e0b6f9f968f7368eef7915b1d580edc343514e8aa"),
    "DepthEstimation/Data/DepthEstimation.conf": ("57A7F48B-64A1-4D7A-9C30-3FA0617DFB8F", "c63b72e12ddd57c1b633a0508af748d2abb99ca41ffd4f84e9d4f997cbe5bacf"),
    "FaceSkinEvenBeautify/Data/FaceSkinEvenBeautify.conf": ("18F0D028-164D-4AE8-8566-ABF208AE6F14", "fc13145843291669cb82a6cb3d928cef95906d9e713cef481484292df12d0068"),
    "FaceSkinPlumpBeautify/Data/FaceSkinPlumpBeautify.conf": ("27918779-6894-4B6C-948D-0F09A8C8E8C3", "785718957d34f39edd1831b6507c5fa991c4ea414f8ee4e6191d35eea34d2869"),
    "FadeFilm/Data/FadeFilm.conf": ("131973D4-7098-4009-A8FC-9F479DC23BDF", "4c2bb55328d1dc183a669c5e0e5d3b96b4e2479cd0c0a94a6546f62f093eea57"),
    "Human_Border/Data/Human_Border.conf": ("391B5862-8487-4DC1-834F-AAC9773E87B6", "e70e923b33dba15b7fbf22e8913684faf272c05987d3f3d99448b1f815c46433"),
    "Human_Noise/Data/Human_Noise.conf": ("10102F36-07A1-45E4-A546-89C9B88CB67B", "fc1fec9817f2e9789c1a4c319faf380cbfd6fd58553dd9060cd718b4028fc296"),
    "HumanFaceIdTrack/Data/HumanFaceIdTrack.conf": ("2BB6ED83-F217-4688-90C2-70CC7FAE2296", "1cffd1c8d63c0ed98af16ece1590483ac9d9ae091e47e931d215991cd7f0733e"),
    "HumanFaceInfo/Data/HumanFaceInfo.conf": ("AD36FDCA-6B5E-4399-8625-DE97EBF12E41", "fe5252203e7cce73876ac3547eb2eb5d706eee4e2f3b51ff01e7b25a17bed1df"),
    "HumanPoseEstmation/Data/HumanPoseEstmation.conf": ("02E5BBF3-8C49-4392-9B0F-5B72E56FC762", "955e0563ddfb7ab3ea096bf05fd61fe6b3331d2144b7a133e09bf629fefb9a62"),
    "HumanSegCapture/Data/HumanSegCapture.conf": ("7208B311-D2F9-456D-B556-CFA222B130B7", "115bf2f1b2edab9a78778b26a6b6ed2491e5ca8b09777d52e2d6b8928c9c4959"),
    "HumanSegEffect/Data/HumanSegEffect.conf": ("2193B116-1AD4-49F4-84A1-FFA3CB983A94", "250c374810d02cd49f2e3e1c4a8c7bd0cb9e6c04d587219a484fb1e25395eb9a"),
    "HumanSegHighaccMask/Data/HumanSegHighAccMask.conf": ("D4BFB781-5506-494C-B9AB-738D79814B60", "79911732f8e118425a43f3c7468f6c736897a3bbd07cdcf028281ebc919a5b00"),
    "HumanSegmentation/Data/HumanSegmentation.conf": ("974A1C95-921E-4D28-89D5-23B7B249589A", "53d219cd1bd1f5d200fb6e491b1f74d02cbbcdb156b1819f6b0d7c6727759a4c"),
    "HumanSegmentationBackChange/Data/HumanSegmentationBackChange.conf": ("496B0B93-9A49-4280-BB77-E939E2D51139", "4e30202d068ab5b33e23325882d370ae44c17cb684d4fcec00a8e126db9272a8"),
    "HumanSegmentationCaptureBlur/Data/HumanSegmentationCaptureBlur.conf": ("1AEA14C6-59BC-491F-A1D1-EB02009706B7", "490fcc1f0e1d93f047c79ddbfe8208f5ae321ae26989f69e686a79eefbcb1603"),
    "HumanSegSequenceFrame/Data/HumanSegSequenceFrame.conf": ("3092F414-FEBF-4389-BEDE-7DB1C98B9734", "17ef0af46f58bcc0aa1a5ae74610f358bcf5fd4395d390116f7ecfb781c26b45"),
    "HumanSkinSegment/Data/HumanSkinSegment.conf": ("B6812345-039A-49CB-BEBB-339EACCD00F0", "7aa22c84242f5e43f871085d68051fb5e0afed1be170061debb3ac949cbefb27"),
    "NormalGenerate/Data/NormalGenerate.conf": ("06C45B3A-CFE8-437D-81BF-18E8F603FB6C", "b23a97d89cf6bd3a3e3a51514157bc1fbe66c9c9f7c00fe64f5e1f46428e5e6e"),
    "SemanticSegment/Data/SemanticSegment.conf": ("05BC8619-BBEC-4F36-8898-303E6E7A3D2F", "65faa258d7572be383fa0adf941e9d0cb264f3f4d967d33a66269f060e340b9a"),
    "SemanticSegmentEffect/Data/SemanticSegmentEffect.conf": ("816995FA-3453-496B-BDBF-52244B4E6C5E", "3ce3fc97355772bb9c3a0abe87658df3f2e3072d33c56670e102a681c747e683"),
    "SensetimeFaceInfo/Data/SensetimeFaceInfo.conf": ("0C670CEA-AF42-4309-B86B-7A3169EAC541", "04b01d4914860a1766b5f184d8f28abf19504725f2d00f9a1830c806264dac17"),
    "WhiteWiperSegmentaion/Data/WhiteWiperSegmentaion.conf": ("B973C9F9-F03A-4414-B2AB-C3E39C79D9D6", "4e42afe6a6e02e26bc4ebe9fb39ea7c3c5bf8219c2d238aa62744cc3563312ef"),
}
CUTOUTS = {"BodySegmentation", "CatDogSegment", "HumanSegCapture", "HumanSegEffect",
           "HumanSegHighaccMask", "HumanSegmentation", "HumanSkinSegment", "SemanticSegment"}
NATIVE = CUTOUTS | {"Cover_RemoveBG", "Human_Border", "Human_Noise", "HumanSegmentationBackChange",
                   "HumanSegmentationCaptureBlur", "HumanSegSequenceFrame"}


def component_name(rel):
    return Path(rel).parts[0]


def inspect_ai(folder, rel):
    return inspect_pinned_component(folder, rel, COMPONENTS, component_name(rel), NATIVE)


def component_rows(item, app_root):
    if item.name != "AiEffect":
        return
    for rel in COMPONENTS:
        rec = inspect_ai(item, rel)
        if rec:
            yield {"key": f"builtin:effect-plugin-component:AiEffect:{rec['component']}",
                   "kind": "effect-plugin-component", "name": f"AiEffect: {rec['component']}",
                   "availability": "installed-builtin", "location": item.relative_to(app_root).as_posix(),
                   "descriptors": [], "ai_component_recipe": rec}


def ai_graph(row, install_root, controls, source_matte):
    rec = row["ai_component_recipe"]
    if inspect_ai(_within(install_root, row["location"]), rec["descriptor"]) != rec:
        raise ValueError("Installed AiEffect descriptor changed")
    name = rec["component"]
    if rec["reference_required"]:
        raise ValueError("Opaque model or AiEffect component requires reference output")
    if not source_matte or not isinstance(controls, dict):
        raise ValueError("Explicit native source matte required (e.g. RasterMoves segmentation output)")
    common = {"matte_channel", "native_expand", "native_feather"}
    extra = {
        "Cover_RemoveBG": {"native_outline_width", "native_outline_color", "native_outline_strength"},
        "Human_Border": {"native_outline_width", "native_outline_color", "native_outline_strength"},
        "Human_Noise": {"native_grain_amount"},
        "HumanSegmentationCaptureBlur": {"native_background_blur"},
        "HumanSegSequenceFrame": {"native_layer_opacity"},
    }.get(name, set())
    if set(controls) != common | extra or controls["matte_channel"] not in ("alpha", "luminance"):
        raise ValueError("Explicit native source matte controls required; vendor units unverified")
    nodes = [{"id": "a", "type": "source"}, {"id": "source-matte", "type": "source"},
             {"id": "subject", "type": "matte", "inputs": ["a", "source-matte"],
              "matte_channel": controls["matte_channel"], "expand": controls["native_expand"],
              "feather": controls["native_feather"]}]

    def add(uid, kind, inputs=(), **cfg):
        if inputs:
            cfg["inputs"] = list(inputs)
        nodes.append({"id": uid, "type": kind, **cfg})
        return uid

    def coverage():
        # Use an independent opaque carrier, not source alpha twice.
        plate = add("coverage-plate", "procedural_field", ["a"], field_type="constant", field_value=1,
                    field_alpha_source="opaque")
        return add("coverage", "matte", [plate, "source-matte"], matte_channel=controls["matte_channel"],
                   expand=controls["native_expand"], feather=controls["native_feather"])

    result = "subject"
    if name in ("Cover_RemoveBG", "Human_Border"):
        outline = add("outline", "layer_style", [result], style_type="outline",
                      style_output="combined" if name == "Cover_RemoveBG" else "effect",
                      style_width=controls["native_outline_width"], style_color=controls["native_outline_color"],
                      style_strength=controls["native_outline_strength"])
        result = outline if name == "Cover_RemoveBG" else add("result", "composite", ["a", outline], mode="over")
    elif name == "Human_Noise":
        grain = add("grain", "optical", ["a"], optic="grain", optic_amount=controls["native_grain_amount"])
        result = add("result", "optical", ["a", grain, coverage()], optic="masked_mix")
    elif name == "HumanSegmentationBackChange":
        add("background", "source")
        result = add("result", "composite", ["background", result], mode="over")
    elif name == "HumanSegmentationCaptureBlur":
        blur = add("blur", "optical", ["a"], optic="box_blur", optic_amount=1,
                   optic_size=controls["native_background_blur"])
        result = add("result", "optical", [blur, "a", coverage()], optic="masked_mix")
    elif name == "HumanSegSequenceFrame":
        opacities = controls["native_layer_opacity"]
        if not isinstance(opacities, dict) or set(opacities) != {"background", "behind-subject", "subject", "foreground"}:
            raise ValueError("Explicit opacity for each supplied native sequence plate required")
        for uid in ("background", "behind-subject", "foreground"):
            add(uid, "source", opacity=number(opacities[uid], uid, minimum=0, maximum=1))
        subject = add("subject-opacity", "opacity", [result],
                      opacity=number(opacities["subject"], "subject opacity", minimum=0, maximum=1))
        result = add("result", "composite", ["background", "behind-subject", subject, "foreground"], mode="over")
    if name in ("Human_Noise", "HumanSegmentationCaptureBlur"):
        nodes = [node for node in nodes if node["id"] != "subject"]
    graph = {"nodes": nodes, "output": result}
    EffectGraph(graph)
    return graph
