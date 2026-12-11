"""Native note view dispatch, separate from MIDI ownership and the compositor."""

from .note_arrangement import ArrangementView
from .note_percussion import PercussionView
from .note_pitch_wheel import PitchWheelView
from .note_fingering import FingeringView
from .note_score import ScoreView
from .note_impacts import NoteImpactsView
from .note_generated import MidiStaveView
from .note_spatial import SpatialScoreView
from .note_instrument import InstrumentView
from .note_kinetic import KineticInstrumentView
from .note_harmony import HarmonicLatticeView
from .note_voice_ribbons import VoiceRibbonsView
from .note_groove import GrooveMicroscopeView
from .note_motif import MotifMapView
from .note_photo_fretboard import PhotoFretboardView
from .note_practice import KeyboardPracticeView, RhythmReceptorsView, VocalGuideView

SETTINGS = {
    "arrangement": "arrangement",
    "drum-lanes": "drums",
    "pad-grid": "drums",
    "pitch-wheel": "wheel",
    "fretboard": "fretboard",
    "tablature": "fretboard",
    "score": "score",
    "note-impacts": "impacts",
    "vocal-guide": "vocal",
    "rhythm-receptors": "rhythm",
    "keyboard-practice": "practice",
    "midi-stave": "stave",
    "midi-tab": "fretboard",
    "spatial-score": "spatial",
    "keyboard-3d": "instrument",
    "guitar-3d": "instrument",
    "kinetic-instrument": "kinetic",
    "harmonic-lattice": "harmony",
    "voice-ribbons": "ribbons",
    "groove-microscope": "groove",
    "motif-map": "motif",
    "photo-fretboard": "photo_fretboard",
}
LABELLED = frozenset(set(SETTINGS) - {"score", "note-impacts"})


def make_view(layer):
    if layer.view == "arrangement":
        return ArrangementView(layer, layer.cfg.get("arrangement", {}))
    if layer.view in ("drum-lanes", "pad-grid"):
        return PercussionView(layer, layer.cfg.get("drums", {}))
    if layer.view == "pitch-wheel":
        return PitchWheelView(layer, layer.cfg.get("wheel", {}))
    if layer.view in ("fretboard", "tablature", "midi-tab"):
        return FingeringView(layer, layer.cfg.get("fretboard", {}))
    if layer.view == "score":
        return ScoreView(layer, layer.cfg.get("score", {}))
    if layer.view == "note-impacts":
        return NoteImpactsView(layer, layer.cfg.get("impacts", {}))
    if layer.view == "vocal-guide":
        return VocalGuideView(layer, layer.cfg.get("vocal", {}))
    if layer.view == "rhythm-receptors":
        return RhythmReceptorsView(layer, layer.cfg.get("rhythm", {}))
    if layer.view in ("keyboard-3d", "guitar-3d"):
        return InstrumentView(layer, layer.cfg.get("instrument", {}))
    if layer.view == "photo-fretboard":
        return PhotoFretboardView(layer, layer.cfg.get("photo_fretboard", {}))
    if layer.view == "groove-microscope":
        return GrooveMicroscopeView(layer, layer.cfg.get("groove", {}))
    if layer.view == "motif-map":
        return MotifMapView(layer, layer.cfg.get("motif", {}))
    if layer.view == "voice-ribbons":
        return VoiceRibbonsView(layer, layer.cfg.get("ribbons", {}))
    if layer.view == "harmonic-lattice":
        return HarmonicLatticeView(layer, layer.cfg.get("harmony", {}))
    if layer.view == "kinetic-instrument":
        return KineticInstrumentView(layer, layer.cfg.get("kinetic", {}))
    if layer.view == "spatial-score":
        return SpatialScoreView(layer, layer.cfg.get("spatial", {}))
    if layer.view == "midi-stave":
        return MidiStaveView(layer, layer.cfg.get("stave", {}))
    if layer.view == "keyboard-practice":
        return KeyboardPracticeView(layer, layer.cfg.get("practice", {}))
    return None
