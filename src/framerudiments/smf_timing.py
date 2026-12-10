"""Shared exact offline timing for synchronous Standard MIDI Files."""
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from .io import integer
from .note_timeline import MAX_BYTES, MAX_NOTES


MAX_SMF_EVENTS = MAX_NOTES * 4


@dataclass(frozen=True, slots=True)
class StandardMIDI:
    reference: dict
    midi_type: int
    ppqn: int
    parser: str
    track_names: dict
    events: tuple
    tempo_changes: int


def read_smf(project, reference):
    """Read once from the verified pin; return exact elapsed seconds for each event."""
    ref = project.ref(reference)
    with Path(ref["path"]).open("rb") as source:
        raw = source.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("MIDI file exceeds the bounded import budget")
    if sha256(raw).hexdigest() != ref["sha256"]:
        raise ValueError("MIDI input changed during import")
    try:
        import mido
    except ImportError as exc:
        raise RuntimeError("SMF import needs the optional framerudiments[notes] extra") from exc
    midi = mido.MidiFile(file=BytesIO(raw), clip=False)
    if midi.type not in (0, 1) or not 1 <= midi.ticks_per_beat <= 32767:
        raise ValueError("SMF import supports synchronous type 0/1 with positive PPQN only")
    if not 1 <= len(midi.tracks) <= 128:
        raise ValueError("MIDI track budget exceeded")
    events, track_names = [], {}
    for track, messages in enumerate(midi.tracks):
        ticks = 0
        for index, message in enumerate(messages):
            if message.type == "track_name" and str(track) not in track_names:
                name = "".join(c if c.isprintable() else " " for c in message.name).strip()[:80]
                if name:
                    track_names[str(track)] = name
            ticks += integer(message.time, "MIDI delta ticks")
            events.append((ticks, track, index, message))
            if len(events) > MAX_SMF_EVENTS:
                raise ValueError("MIDI message budget exceeded")
    events.sort(key=lambda row: row[:3])
    tempo, previous, elapsed = 500000, 0, Fraction(0)
    tempo_at_tick, timed = {}, []
    for tick, track, _index, message in events:
        elapsed += Fraction((tick - previous) * tempo, midi.ticks_per_beat * 1000000)
        previous = tick
        if message.type == "set_tempo":
            tempo = integer(message.tempo, "MIDI tempo", minimum=1, maximum=0xFFFFFF)
            if tick in tempo_at_tick and tempo_at_tick[tick] != tempo:
                raise ValueError("Conflicting simultaneous MIDI tempos")
            tempo_at_tick[tick] = tempo
        timed.append((elapsed, tick, track, message))
    return StandardMIDI(ref, midi.type, midi.ticks_per_beat, "mido " + mido.version.__version__,
                        track_names, tuple(timed), len(tempo_at_tick))
