"""Native sample-clock audio effect DAG for PCM mix preparation.

Signals are integer PCM32 units with explicit internal headroom. Stateful DSP
uses continuous per-node state; block boundaries never reset effects.
"""
from copy import deepcopy
from fractions import Fraction

from .keyframes import ExactEnvelope, exact_rational
from .audio_dsp import DSP_KINDS, MAX_STATE_BYTES, compile_dsp
from .musical_timing import TICKS_PER_BEAT, PIPS_PER_BEAT

SCHEMA = "framerudiments.audio-effect-graph.v1"
MAX_NODES = 32
MAX_VISUAL_OUTPUTS = 16
HEADROOM = 2**45
CONTROLS = {"gain": ("gain", 0, 16, 1), "balance": ("balance", -1, 1, 0),
            "crossfade": ("mix", 0, 1, Fraction(1, 2))}
KINDS = {"copy": 1, "gain": 1, "balance": 1, "polarity": 1, "sum": 2, "crossfade": 2, **dict.fromkeys(DSP_KINDS, 1), "sidechain_duck": 2}


def _rational(value, label, low, high):
    value = exact_rational(value, label, denominator_limit=1_000_000)
    if not low <= value <= high:
        raise ValueError(f"Audio graph {label} outside bounds")
    return value


def _scale(value, factor):
    product = int(value) * factor.numerator
    result = (abs(product) + factor.denominator // 2) // factor.denominator
    return -result if product < 0 else result


class AudioEffectGraph:
    """Default mixed input, explicit master clip ports, arbitrary acyclic branches and one output."""

    def __init__(self, spec, channels, *, master=False, rate=None):
        if (not isinstance(spec, dict) or set(spec) - {"schema", "nodes", "output", "beat_clock", "visual_outputs", "inputs"}
                or spec.get("schema") != SCHEMA or not isinstance(spec.get("nodes"), list)
                or not 1 <= len(spec["nodes"]) <= MAX_NODES):
            raise ValueError("Invalid native audio effect graph")
        self.channels = channels
        self.config = deepcopy(spec)
        external=spec.get("inputs",[])
        if (not isinstance(external,list) or len(external)>16 or (external and not master)
                or any(not isinstance(uid,str) or not uid.startswith("clip:") or not 6<=len(uid)<=128 for uid in external)
                or len(set(external))!=len(external)):
            raise ValueError("Audio graph additional inputs require distinct explicit master clip branches")
        self.external_inputs=tuple(external)
        self.nodes = {}
        self.order = []
        self.dsp = {}
        self.rate = rate
        self.next_position = None
        self.state_bytes = 0
        beat = spec.get("beat_clock")
        self.beat = None
        if beat is not None:
            if (not isinstance(beat, dict) or set(beat) != {"bpm", "zero_sample"}
                    or type(beat["zero_sample"]) is not int or not 0 <= beat["zero_sample"] <= 2**31-1):
                raise ValueError("Audio graph beat clock needs exact BPM and zero sample")
            self.beat = (_rational(beat["bpm"], "BPM", 1, 1000), beat["zero_sample"])
            self.config["beat_clock"]["bpm"] = str(self.beat[0])
        for node in self.config["nodes"]:
            if not isinstance(node, dict):
                raise ValueError("Audio graph node needs an object")
            uid, kind, inputs = node.get("id"), node.get("type"), node.get("inputs")
            if (not isinstance(uid, str) or not uid or len(uid) > 128 or uid == "input" or uid in self.external_inputs or uid in self.nodes
                    or not isinstance(kind, str) or kind not in KINDS or not isinstance(inputs, list)
                    or len(inputs) != KINDS[kind] or any(not isinstance(x, str) for x in inputs)):
                raise ValueError("Invalid or duplicate audio graph node")
            if kind == "balance" and channels != 2:
                raise ValueError("Audio graph balance requires stereo")
            if kind in DSP_KINDS:
                processor = compile_dsp(node, rate, channels, self.beat)
                self.state_bytes += processor.state_bytes
                if self.state_bytes > MAX_STATE_BYTES:
                    raise ValueError("Audio DSP state exceeds graph memory budget")
                self.dsp[uid] = processor
                self.nodes[uid] = (kind, inputs, None, None, None)
                continue
            control = CONTROLS.get(kind)
            allowed = {"id", "type", "inputs"} | ({control[0], "animation"} if control else set())
            if set(node) - allowed:
                raise ValueError("Unknown audio graph node control")
            value = clock = curve = None
            if control:
                name, low, high, default = control
                value = _rational(node.get(name, str(default)), name, low, high)
                node[name] = str(value)
                animation = node.get("animation")
                if animation is not None:
                    if (not isinstance(animation, dict) or set(animation) != {"clock", "keys"}
                            or animation["clock"] not in ("clip", "timeline", "beats", "ticks", "pips")
                            or master and animation["clock"] == "clip"):
                        raise ValueError("Invalid audio graph automation clock")
                    clock = animation["clock"]
                    if clock in ("beats", "ticks", "pips") and self.beat is None:
                        raise ValueError("Musical audio graph automation requires an explicit beat clock")
                    curve = ExactEnvelope.from_spec({"keys": animation["keys"]}, minimum=low, maximum=high)
                    node["animation"] = {"clock": clock, **curve.document()}
            self.nodes[uid] = (kind, inputs, value, clock, curve)
        self.output = spec.get("output")
        if not isinstance(self.output, str) or self.output not in self.nodes:
            raise ValueError("Audio graph output must name a node")
        visiting, done = set(), {"input",*self.external_inputs}
        used_external=set()

        def visit(uid):
            if uid in self.external_inputs:
                used_external.add(uid)
            if uid in done:
                return
            if uid in visiting or uid not in self.nodes:
                raise ValueError("Audio graph has a cycle or unknown input")
            visiting.add(uid)
            for dependency in self.nodes[uid][1]:
                visit(dependency)
            visiting.remove(uid)
            done.add(uid)
            self.order.append(uid)

        visual_outputs=spec.get("visual_outputs",[])
        if (not isinstance(visual_outputs,list) or len(visual_outputs)>MAX_VISUAL_OUTPUTS
                or any(not isinstance(uid,str) or uid not in self.nodes for uid in visual_outputs)
                or len(set(visual_outputs))!=len(visual_outputs)):
            raise ValueError("Audio graph visual_outputs must name distinct existing nodes")
        self.visual_outputs=tuple(visual_outputs)
        visit(self.output)
        for uid in self.visual_outputs:
            visit(uid)
        if len(self.order) != len(self.nodes) or used_external!=set(self.external_inputs):
            raise ValueError("Audio graph has unreachable nodes or declared input branches")

    def _factor(self, clock, curve, value, absolute, offset, rate):
        if curve is None:
            return value
        if clock == "clip":
            time = Fraction(offset, rate)
        elif clock == "timeline":
            time = Fraction(absolute, rate)
        else:
            bpm, zero = self.beat
            time = Fraction(absolute-zero, rate) * bpm / 60
            if clock == "ticks":
                time *= TICKS_PER_BEAT
            elif clock == "pips":
                time *= PIPS_PER_BEAT
        return curve.sample(time)

    def process(self, values, *, first, offset, rate, numpy=None, visual_sink=None, source_values=None):
        """Process interleaved Python PCM or a (samples, channels) NumPy block."""
        branches={} if source_values is None else source_values
        if not isinstance(branches,dict) or set(branches)!=set(self.external_inputs):
            raise ValueError("Audio graph requires exactly its declared clip input branches")
        for branch in branches.values():
            if len(branch)!=len(values) or numpy is not None and branch.shape!=values.shape:
                raise ValueError("Audio graph branch must share programme sample grid")
        signals = {"input": values,**branches}
        channels = self.channels
        if self.dsp:
            frames = len(values) if numpy is not None else len(values)//channels
            if (rate != self.rate or (self.next_position is None and offset != 0)
                    or (self.next_position is not None and self.next_position != (first, offset))):
                raise ValueError("Stateful audio graph requires contiguous sample blocks from its beginning")
            self.next_position = (first+frames, offset+frames)

        def scale_array(data, factor):
            num, den = factor.numerator, factor.denominator
            # Bound intermediate multiplication even for rational gains.
            whole, rem = numpy.divmod(numpy.abs(data), den)
            return numpy.sign(data) * (whole*num + (rem*num + den//2)//den)

        for uid in self.order:
            kind, inputs, value, clock, curve = self.nodes[uid]
            a = signals[inputs[0]]
            b = signals[inputs[1]] if len(inputs) == 2 else None
            if uid in self.dsp:
                data = a.ravel().tolist() if numpy is not None else a
                if any(abs(x) > HEADROOM for x in data):
                    raise ValueError("Audio graph exceeds internal headroom")
                if kind=="sidechain_duck":
                    detector=b.ravel().tolist() if numpy is not None else b
                    if any(abs(x)>HEADROOM for x in detector):
                        raise ValueError("Audio graph detector exceeds internal headroom")
                    out=self.dsp[uid].process(data,HEADROOM,detector)
                else:
                    out = self.dsp[uid].process(data, HEADROOM)
                if numpy is not None:
                    out = numpy.asarray(out,dtype=numpy.int64).reshape(-1,channels)
            elif numpy is not None and curve is None:
                if kind == "copy":
                    out = a
                elif kind == "polarity":
                    out = -a
                elif kind == "sum":
                    out = a+b
                elif kind == "gain":
                    out = scale_array(a, value)
                elif kind == "balance":
                    out = numpy.column_stack((scale_array(a[:, 0], 1-max(value, 0)),
                                              scale_array(a[:, 1], 1+min(value, 0))))
                else:
                    out = scale_array(a, 1-value)+scale_array(b, value)
                if numpy.any(numpy.abs(out) > HEADROOM):
                    raise ValueError("Audio graph exceeds internal headroom")
            else:
                if numpy is not None:
                    a = a.ravel().tolist()
                    b = b.ravel().tolist() if b is not None else None
                out = []
                factor = value
                for i, sample in enumerate(a):
                    if curve is not None and i % channels == 0:
                        frame = i//channels
                        factor = self._factor(clock, curve, value, first+frame, offset+frame, rate)
                    if kind == "copy":
                        v = sample
                    elif kind == "polarity":
                        v = -sample
                    elif kind == "sum":
                        v = sample+b[i]
                    elif kind == "gain":
                        v = _scale(sample, factor)
                    elif kind == "balance":
                        v = _scale(sample, 1-max(factor, 0) if i % 2 == 0 else 1+min(factor, 0))
                    else:
                        v = _scale(sample, 1-factor)+_scale(b[i], factor)
                    if abs(v) > HEADROOM:
                        raise ValueError("Audio graph exceeds internal headroom")
                    out.append(v)
                if numpy is not None:
                    out = numpy.asarray(out, dtype=numpy.int64).reshape(-1, channels)
            signals[uid] = out
            if visual_sink is not None and uid in self.visual_outputs:
                visual_sink(uid,first,out,numpy)
        return signals[self.output]
