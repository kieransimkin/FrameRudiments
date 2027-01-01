"""Resolve exact, already-installed Filmora assets without downloads or copies."""
import os
from pathlib import Path

from . import pin
from .filmora_catalog_assets import _within
from .filmora_effects import DARK_SPELL_ID, ENERGY_OVERLAY_ID, FILM_GLOW_ID, KUAI_SUO_ID, PSYCHEDELIC_GLITCH_ID, ASSET_PROFILES
from .filmora_transitions import OPTICAL_PROFILE, VLOG_MASK_ID, SFX_GLITCH_ID

# Known package-relative filename and observed SHA256. No external lookup,
# no filename-only fallback, and no traversal of unrelated user data.
COMPONENTS = {
    PSYCHEDELIC_GLITCH_ID: {
        f"effect-graph:{PSYCHEDELIC_GLITCH_ID}": (
            "filter/3_Psychedelic_Glitch/Data/Psychedelic Glitch.conf",
            "63cd40bd5d93c148ad79280f007072ac7e36eb4898544dd8525766bd5e8a7f3a"),
    },
    VLOG_MASK_ID: {
        f"transition-mask:{VLOG_MASK_ID}": (
            "transition/2_My_Daily_Vlog_Vol2_Pack_Transition_02/Data/My Daily Vlog Vol2 Pack Transition 02_L0.mp4",
            "5abce057405ea472654a0eeacf6e54906f06f23020dd9e33b98261aff639ed3c"),
    },
    ENERGY_OVERLAY_ID: {
        f"effect-overlay:{ENERGY_OVERLAY_ID}:color": (
            "overlay/4_Energy_VFX_Overlay_12_16-9/Data/Energy VFX Overlay 12 16-9.MP4",
            "8d3b1742e255ad85af774c2fee9e39bd4f23435d4dbc09aa74689096d68ed753"),
        f"effect-overlay:{ENERGY_OVERLAY_ID}:alpha": (
            "overlay/4_Energy_VFX_Overlay_12_16-9/Data/Energy VFX Overlay 12 16-9_L0.MP4",
            "97ae3a498a0a2f1df1db455a9da31d3c58729ae44e3ddc620be38c8e3e3891b6"),
    },
    KUAI_SUO_ID: {
        f"effect-graph:{KUAI_SUO_ID}": ("filter/3_Kuai_Suo/Data/project.json",
            "82354931d5da35adf91c329a538629a71c95bf58ebe044c015f193c3136e9201"),
    },
    DARK_SPELL_ID: {
        f"effect-graph:{DARK_SPELL_ID}": ("filter/3_Dark_Spell_03/Data/project.json",
            "2d5d21ac84496b1d7e36ece4882cbc2045872898e9bf4394294f9868d4f0ec73"),
        f"effect-overlay:{DARK_SPELL_ID}:color": ("filter/3_Dark_Spell_03/Data/03.mp4",
            "bb923f98d700f903a0f2846c5c6d1b9915234958924bcd2428a88e20f3cd8734"),
        f"effect-overlay:{DARK_SPELL_ID}:second": (
            "filter/3_Dark_Spell_03/Data/video_3f14e3a2_51bc_45a1_86ac_149261c839a5.mp4",
            "7cfc46bdb21aa298683aadec2eaeccfd24e0abd45019132768be4d8b3f6291e7"),
    },
    FILM_GLOW_ID: {
        f"effect-graph:{FILM_GLOW_ID}": ("filter/3_Film_Glow_Leak/Data/project.json",
            "16a664c7b41e1bb4fd9c6ae75c86c70edbeaf971f7576c3acea21e83fd95b741"),
        f"effect-overlay:{FILM_GLOW_ID}:color": ("filter/3_Film_Glow_Leak/Data/light leak 02.mp4",
            "c4690704f4cc15f0feee0e13f9417033ac28683867b86a077495f3516688e0d5"),
        f"effect-lut:{FILM_GLOW_ID}": ("filter/3_Film_Glow_Leak/Data/Clean Exposure.png",
            "0174f05a4333fdce9f26daee240840b90f8c957507160a5f7d2f02f9662e6d9d"),
    },
    SFX_GLITCH_ID: {
        f"transition-audio:{SFX_GLITCH_ID}": ("resSoundEffectTransition/98_Glitch_SFX_02/Data/4.mp3",
            "953329b39b4349562201f20a71df8d172e345f855b4cf5cf6a36b2b24ba00baa"),
    },
}


def installed_root(root):
    if root != "auto":
        return Path(root) if root is not None else None
    appdata = os.environ.get("APPDATA")
    return (Path(appdata) / "Wondershare" / "Wondershare Filmora" / "Download" / "Filmora"
            if os.name == "nt" and appdata else None)


def bind_installed_assets(timelines, media, *, root, effects_profile=None, transition_profile=None):
    """Only fill missing bindings for referenced enabled resources.

    Explicit media overrides remain authoritative. A sound-effect original can
    be resolved only with an already supplied decode receipt; no decoder or
    downloader is launched. Existing candidate validators still verify all
    resource metadata, exact clocks and asset structure.
    """
    result = dict(media)
    root = installed_root(root)
    if root is None or not root.is_dir():
        return result, {}
    eligible = set()
    if effects_profile in ASSET_PROFILES:
        eligible.update((ENERGY_OVERLAY_ID, KUAI_SUO_ID, DARK_SPELL_ID, FILM_GLOW_ID, PSYCHEDELIC_GLITCH_ID))
    if transition_profile == OPTICAL_PROFILE:
        eligible.add(VLOG_MASK_ID)
        if f"transition-audio-decode:{SFX_GLITCH_ID}" in media:
            eligible.add(SFX_GLITCH_ID)
    referenced = set()
    pending = [timelines]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            eid = node.get("id")
            if transition_profile == OPTICAL_PROFILE and "timeline_json_" in node:
                from .filmora_energy_burst import is_energy_burst
                if is_energy_burst(node):
                    referenced.add(ENERGY_OVERLAY_ID)
            if isinstance(eid, str) and eid in eligible and node.get("enable", True) is True:
                referenced.add(eid)
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
    evidence = {}
    for eid in sorted(referenced):
        for key, (relative, expected) in COMPONENTS[eid].items():
            if key in result:
                continue
            try:
                path = _within(root, relative)
                ref = pin(path)
                if ref["sha256"] != expected:
                    evidence[key] = {"status": "fingerprint-mismatch"}
                    continue
                result[key] = path
                evidence[key] = {"status": "pinned-installed", "sha256": expected}
            except (OSError, ValueError):
                evidence[key] = {"status": "unavailable-local-asset"}
    return result, evidence
