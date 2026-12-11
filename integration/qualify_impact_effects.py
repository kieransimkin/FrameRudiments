"""Compare starting on a musical anchor with landing an impact on it."""

from argparse import ArgumentParser
from collections import defaultdict
from contextlib import ExitStack, closing
from hashlib import sha256
from html import escape
from math import cos, pi, sin
from pathlib import Path
from subprocess import PIPE, Popen

from PIL import Image, ImageDraw, ImageFont

from framerudiments import Compositor, Project
from framerudiments.encoding import binaries
from framerudiments.preview_stream_profile import temporary_preflight
from framerudiments.sonic_cue_inspection import inspect_artwork_cues, write_artwork_cues
from qualify_pressure_emblem import FPS, source_inputs
from qualify_sonic_visualisers import pin, write
from qualify_ukf_visual_suite import check_video, peak, require, template

START, END = 19.0, 22.5
LEAD, TAIL = 0.36, 0.31
FRAMES = round((END - START) * FPS)
CASES = {"widescreen": (384, 216), "portrait": (216, 384)}
MODES = {
    "spectral-caustics-artwork": ("Spectral Caustics", "beat", "Two-beat grid · Bass and treble control different bands of light."),
    "chromatic-shatter": ("Chromatic Shatter", "peak", "Original snare-band peak · Fragments rejoin on the next beat."),
    "orbital-squeeze": ("Orbital Squeeze", "cue", "Drop pulls the plate into a ring lens; Release lets it expand."),
    "relief-stamp": ("Relief Stamp", "cue", "Drop stamps the art into metal; Release lets the colour return."),
    "darkroom-sweep": ("Darkroom Sweep", "cue", "A colour negative rolls in, then clears exactly at Clean."),
    "prismatic-outline": ("Prismatic Outline", "cue", "Coloured edges split apart, then reunite exactly at Clean."),
    "chromatic-refocus": ("Chromatic Refocus", "cue", "Colour planes split at Drop, begin converging at Release, and resolve at Clean."),
    "mirror-cascade": ("Mirror Cascade", "cue", "The live plate folds into repeating reflections. Bass tilts the folds."),
    "photon-weave": ("Photon Weave", "cue", "Crossing ribbons weave the live plate together. Highs light the strands."),
    "turbine-glass": ("Turbine Glass", "cue", "Curved glass blades advance one position per half beat, then clear."),
    "cue-curves": ("Shaped Cue Motion", "cue", "Same Turbine Glass cues; the right panel delays the wind-up and holds longer before clearing."),
    "rain-glass": ("Rain Glass", "cue", "Dozens of small water lenses refract the live artwork; highs light the edges."),
    "risograph-bloom": ("Risograph Bloom", "cue", "Three ink screens misregister on bass, then clear back to the live artwork."),
    "elastic-tiles": ("Elastic Tiles", "cue", "A ripple of hinged image tiles travels diagonally across the artwork."),
    "orbit-imprints": ("Orbit Imprints", "cue", "Coloured copies of the live frame orbit in a staggered arc."),
    "pulse-swing": ("Swung Artwork Pulses", "cue", "Straight half-beats versus a 2:1 swing on Elastic Tiles."),
    "pulse-rate-cues": ("Freeze and Double Time", "cue", "Orbit Imprints pauses mid-orbit, then resumes at double speed without snapping to a new pose."),
    "pulse-rate-ramp": ("Ease to Double Time", "cue", "Compare an immediate speed change with a smooth acceleration that lands on a named cue."),
    "pulse-pose-lock": ("Land on a Pose", "cue", "Orbit Imprints steers to a quarter-turn at an authored cue without rescheduling the beat."),
    "louver-flip": ("Louver Flip", "cue", "Artwork slats turn from face-on to edge-on at Pose Lock, then flip over."),
    "pendulum-lens": ("Pendulum Lens", "cue", "A strip of curved glass swings to the right at Pose Lock, then swings back."),
    "pose-route": ("Two Routes to One Pose", "cue", "Compare the shortest steering correction with a forward correction plus one full turn."),
    "frost-bloom": ("Frost Bloom", "cue", "Six-sided ice branches spread across the live artwork, then melt back to a clean plate."),
    "holographic-foil": ("Holographic Foil", "cue", "The artwork catches a rotating rainbow sweep synchronized to the half-beat."),
    "signal-stitches": ("Signal Stitches", "cue", "The artwork turns into satin stitchwork. Bass thickens the threads; highs catch their sheen."),
    "aurora-cutout": ("Aurora Cutout", "cue", "The artwork lights up in drifting curtains, with bright detail picked out by the highs."),
    "gobo-orbit": ("Gobo Orbit", "cue", "A revolving stencil projects a patterned spotlight over the live artwork."),
    "paper-shadow-stack": ("Paper Shadow Stack", "cue", "Cut-paper layers cast bass-driven shadows that turn with the pulse."),
    "collage-peel": ("Collage Peel", "cue", "A ragged paper edge lifts off the artwork to reveal a second print underneath."),
    "ink-drift": ("Ink Drift", "cue", "The live colours fold into flowing marbled veins, then resolve back to the original."),
    "tidal-mirror": ("Tidal Mirror", "cue", "A reflected image shimmers below a moving waterline."),
    "prism-current": ("Prism Current", "cue", "Ripples pull the live image's colour channels apart locally, then bring them back together."),
    "wire-relief": ("Wire Relief", "cue", "A glowing wire grid bends to the brightness of the live artwork."),
    "facet-mosaic": ("Facet Mosaic", "cue", "Triangular glass facets take their colour from the live artwork as light sweeps across."),
    "spiral-tunnel": ("Spiral Tunnel", "cue", "The live image wraps inward around a spiralling tunnel wall."),
    "halo-eclipse": ("Halo Eclipse", "cue", "Broken rings reveal the image in bands that counter-rotate on the beat."),
    "gravity-melt": ("Gravity Melt", "cue", "The picture stretches into looping rivulets with rounded tips."),
    "comet-bloom": ("Comet Bloom", "cue", "Bright details in the live artwork cast a fan of sweeping light tails."),
    "crosshatch-press": ("Crosshatch Press", "cue", "The live image is redrawn with crossed ink lines that build up in the shadows."),
    "salt-print": ("Salt Print", "cue", "A mottled monochrome exposure sweeps through the live image on paper."),
    "zipper-split": ("Zipper Split", "cue", "A moving slider parts the live image and lights the teeth of the seam."),
    "cylinder-roll": ("Cylinder Roll", "cue", "The live image winds around a rotating drum with a curved reflection."),
    "chroma-dial": ("Chroma Dial", "cue", "A shifting palette recolours the live image while keeping neutral detail steady."),
    "lens-ghosts": ("Lens Ghosts", "cue", "Bright features cast coloured reflections that orbit the lens axis."),
    "hex-portal": ("Hex Portal", "cue", "A six-sided window opens onto a turning copy of the current artwork."),
    "ribbon-slalom": ("Ribbon Slalom", "cue", "The live image bends around a field of travelling ribbon waves."),
    "thermal-wake": ("Thermal Wake", "cue", "The artwork glows through a moving false-colour heat field."),
    "contact-sheet-pulse": ("Contact Sheet Pulse", "cue", "Four same-frame exposures take turns catching the light."),
    "moire-screen": ("Moiré Screen", "cue", "Two fine printed screens interfere as one of them moves on the beat."),
    "diamond-split": ("Diamond Split", "cue", "Four mirrored views meet on the seams of a tilting diamond."),
    "interference-pool": ("Interference Pool", "cue", "Two moving ripple sources intersect and refract the live artwork."),
    "banner-wave": ("Banner Wave", "cue", "The live artwork ripples across a banner with its near edge held in place."),
    "split-exposure": ("Split Exposure", "cue", "A cool negative and a warm positive slide across the same frame."),
    "radar-sweep": ("Radar Sweep", "cue", "A rotating phosphor sweep reveals the artwork behind expanding range lines."),
    "slit-stretch": ("Slit Stretch", "cue", "A scanning slit stretches a strip of the current image into a trail."),
    "lens-array": ("Lens Array", "cue", "A sheet of square lenses bends the live artwork and lights each cell in turn."),
    "ember-wash": ("Ember Wash", "cue", "A hot-edged colour band moves across the artwork and leaves a darker grade behind."),
    "silhouette-cast": ("Silhouette Cast", "cue", "The image throws two moving shadows onto a lit screen."),
    "twist-loop": ("Twist Loop", "cue", "A circular ribbon carries the live image through lit turns and mirrored backs."),
    "perspective-carpet": ("Perspective Carpet", "cue", "Repeated copies of the live image travel across a floor toward the viewer."),
    "folded-corners": ("Folded Corners", "cue", "The corners of the print lift and fold inward on staggered timings."),
    "prism-petals": ("Prism Petals", "cue", "A rotating flower-shaped lens bends the live artwork and catches the light."),
    "tilted-planes": ("Tilted Planes", "cue", "Two broad copies of the image lean through opposite perspectives."),
    "pixel-embers": ("Pixel Embers", "cue", "Small, independently moving sparks pick up the colours of the live image."),
    "cellular-reveal": ("Cellular Reveal", "cue", "A staggered field of apertures opens in waves over the artwork."),
    "chromatic-bleed": ("Chromatic Bleed", "cue", "Two pigments spread from the brighter side of a local edge."),
    "radial-punch": ("Radial Punch", "cue", "A close zoom and live-frame streaks land on the Drop cue."),
    "tape-splice": ("Tape Splice", "peak", "A recorded snare-band peak kicks the image into offset strips; they snap clean on the beat."),
    "drop-iris": ("Drop Iris", "cue", "Named Drop cue · The iris closes, holds, then opens."),
    "light-relay": ("Light Relay", "beat", "A light sweep crosses the centre on the beat."),
    "accordion-fold": ("Accordion Fold", "cue", "Art folds into slats on a cue, then opens in beat time."),
}
HOLD_MODES = {"orbital-squeeze", "relief-stamp"}
CLEAR_MODES = {"darkroom-sweep", "prismatic-outline"}
PAIRED_MODES = {"chromatic-refocus", "mirror-cascade", "photon-weave", "turbine-glass", "cue-curves",
                "rain-glass", "risograph-bloom", "elastic-tiles", "orbit-imprints", "pulse-swing",
                "pulse-rate-cues", "pulse-rate-ramp", "pulse-pose-lock", "louver-flip", "pendulum-lens", "pose-route",
                "frost-bloom", "holographic-foil", "signal-stitches", "aurora-cutout", "gobo-orbit", "paper-shadow-stack",
                "collage-peel", "ink-drift", "tidal-mirror", "prism-current", "radial-punch", "wire-relief", "facet-mosaic", "spiral-tunnel", "halo-eclipse", "gravity-melt", "comet-bloom", "crosshatch-press", "salt-print", "zipper-split", "cylinder-roll", "chroma-dial", "lens-ghosts",
                "hex-portal", "ribbon-slalom", "thermal-wake", "contact-sheet-pulse", "moire-screen", "diamond-split",
                "interference-pool", "banner-wave", "split-exposure", "radar-sweep", "slit-stretch", "lens-array", "ember-wash", "silhouette-cast",
                "twist-loop", "perspective-carpet", "folded-corners", "prism-petals", "tilted-planes", "pixel-embers", "cellular-reveal", "chromatic-bleed"}
SPOTLIGHT = ("twist-loop", "perspective-carpet", "folded-corners", "prism-petals", "tilted-planes", "pixel-embers", "cellular-reveal", "chromatic-bleed")
PULSE_MODES = {"turbine-glass", "elastic-tiles", "orbit-imprints", "holographic-foil", "aurora-cutout",
               "gobo-orbit", "paper-shadow-stack", "collage-peel", "ink-drift", "tidal-mirror", "prism-current", "wire-relief", "facet-mosaic", "spiral-tunnel", "halo-eclipse", "gravity-melt", "comet-bloom", "crosshatch-press", "salt-print", "zipper-split", "cylinder-roll", "chroma-dial", "lens-ghosts",
                "hex-portal", "ribbon-slalom", "thermal-wake", "contact-sheet-pulse", "moire-screen", "diamond-split",
                "interference-pool", "banner-wave", "split-exposure", "radar-sweep", "slit-stretch", "lens-array", "ember-wash", "silhouette-cast",
                "twist-loop", "perspective-carpet", "folded-corners", "prism-petals", "tilted-planes", "pixel-embers", "cellular-reveal", "chromatic-bleed"}
POSE_COMPARISONS = {"pulse-pose-lock", "louver-flip", "pendulum-lens", "pose-route"}
COMPARISONS = {
    "cue-curves": ("turbine-glass", ("Default motion", "Shaped motion")),
    "pulse-swing": ("elastic-tiles", ("Straight", "2:1 swing")),
    "pulse-rate-cues": ("orbit-imprints", ("Steady motion", "Freeze + double")),
    "pulse-rate-ramp": ("orbit-imprints", ("Instant double", "Eased double")),
    "pulse-pose-lock": ("orbit-imprints", ("Free orbit", "Pose lock")),
    "louver-flip": ("louver-flip", ("Free flip", "Edge-on lock")),
    "pendulum-lens": ("pendulum-lens", ("Free swing", "Rightmost lock")),
    "pose-route": ("pendulum-lens", ("Shortest route", "Forward + a turn")),
}
RATE_CUES = ((20.8, "Freeze"), (21.0, "Double Time"))
RAMP_CUES = ((20.8, "Accelerate"), (21.15, "Speed Lock"))
POSE_CUES = ((20.8, "Steer"), (21.15, "Pose Lock"))
ALIGNMENTS = ("trigger", "impact")
EFFECT = "timed-art"
COLORS = {"anchor": "#fce5aa", "lead": "#66dcff", "impact": "#ff9bee", "release": "#a9f4bb", "clear": "#ffa96f"}
LABEL, GAP = 50, 8
FOOTER = 84


def demo_plate(root, aspect, size):
    """Draw a new native release-style plate with detail across the distorted regions."""
    w, h = size
    image = Image.new("RGB", size, "#081528")
    draw = ImageDraw.Draw(image)
    u = min(w, h)
    mx, my = w / 2, h * 0.47
    for y in range(h):
        z = (y / h) ** 1.6
        draw.line((0, y, w, y), fill=(5 + int(19 * z), 21 + int(13 * z), 40 + int(41 * z)))
    for k in range(18):
        angle = k * pi / 9
        draw.line((mx, my, mx + u * cos(angle), my + u * sin(angle)), fill="#284364", width=1)
    for r, color, stroke in ((.41, "#346b94", 1), (.35, "#48a6b8", 2), (.30, "#25646f", 1), (.19, "#355e94", 1)):
        r *= u
        draw.ellipse((mx - r, my - r, mx + r, my + r), outline=color, width=stroke)
    for radius, fill in ((.32, "#0d3a53"), (.27, "#124e64"), (.21, "#177484")):
        r = radius * u
        points = [
            (mx + (r if j % 2 == 0 else r * .24) * sin(j * pi / 4),
             my - (r if j % 2 == 0 else r * .24) * cos(j * pi / 4))
            for j in range(8)
        ]
        draw.polygon(points, fill=fill, outline="#8feaff", width=1)
    for i in range(72):
        x, y = (13 + i * 109) % w, (5 + i * 53 + i * i * 13) % h
        draw.point((x, y), fill="#a0c7dc" if i % 3 == 0 else "#6395b3")
    draw.text((mx, h * .84), "STAR LIGHTS GLOW", anchor="mm", fill="#f0f9ff", font=ImageFont.load_default(size=16))
    path = root / f"{aspect}-impact-plate.png"
    image.save(path)
    return dict(colour="#081528", image=pin(path), fit="contain")


def projects_for(base, size, recording, mode, source_type):
    peaks = []
    palette = {
        "risograph-bloom": ["#126d91", "#db3f87", "#e19e20", "#ffe8c6"],
        "signal-stitches": ["#69d9ec", "#df9a75", "#ffe0b2", "#86674f"],
        "aurora-cutout": ["#69fdab", "#48e9fb", "#8879ff", "#f784e8"],
        "gobo-orbit": ["#65e5d9", "#14456b", "#ffb666", "#ffecd4"],
        "paper-shadow-stack": ["#4c3154", "#a55955", "#f1ad70", "#ffebbc"],
        "collage-peel": ["#4aa9be", "#b7614f", "#fabe76", "#ffeddd"],
        "ink-drift": ["#2bdabe", "#cf6bdb", "#405bc9", "#88ddff"],
        "tidal-mirror": ["#9ed8f4", "#0e455c", "#e8cc9c", "#d4fcff"],
        "wire-relief": ["#0b1934", "#125b75", "#50dcd1", "#ffe2a0"],
        "facet-mosaic": ["#152134", "#ffac7d", "#6dc7e1", "#f4e1ab"],
        "spiral-tunnel": ["#08132f", "#ad668d", "#49c7df", "#fbe0aa"],
        "halo-eclipse": ["#142346", "#ffb474", "#36a8a8", "#f4eaa7"],
        "gravity-melt": ["#142b47", "#f78f71", "#60e7d6", "#f7e5ae"],
        "comet-bloom": ["#543e79", "#85dfff", "#ed9fe3", "#fff3c1"],
        "crosshatch-press": ["#201829", "#5a3850", "#b79172", "#fff0bf"],
        "salt-print": ["#271c24", "#7e5649", "#cc9b79", "#f5dfae"],
        "zipper-split": ["#15203a", "#f4968c", "#71e5cb", "#fff5bd"],
        "cylinder-roll": ["#111e37", "#f4b280", "#398c9e", "#fff1b8"],
        "chroma-dial": ["#ff455e", "#f6c63a", "#43e6bc", "#5176ef", "#d94dee"],
        "lens-ghosts": ["#61ffce", "#ffa083", "#9eb9ff", "#f2b1eb"],
        "hex-portal": ["#19213b", "#ffae82", "#4fcde8", "#f9e5b0"],
        "ribbon-slalom": ["#181d3b", "#e69eac", "#56e3d1", "#ffdec5"],
        "thermal-wake": ["#16113d", "#6836a9", "#f15e4c", "#fff4a2"],
        "contact-sheet-pulse": ["#231e35", "#c59e85", "#6cbad8", "#fef5c5"],
        "moire-screen": ["#232450", "#ae437a", "#8aeed9", "#e9c7a5"],
        "diamond-split": ["#191733", "#bd91e5", "#41c9bb", "#f4e9bf"],
        "interference-pool": ["#0a1c34", "#5c5bf7", "#4fe0ef", "#baf8df"],
        "banner-wave": ["#210e27", "#e17867", "#71c7eb", "#ffe8b6"],
        "split-exposure": ["#150f43", "#c44642", "#68dce7", "#fff2bd"],
        "radar-sweep": ["#102235", "#3fba8c", "#77e8b2", "#9affca"],
        "slit-stretch": ["#181631", "#ffac6f", "#328dc0", "#fff4b0"],
        "lens-array": ["#221b37", "#ea7e83", "#65c9ef", "#fff1b4"],
        "ember-wash": ["#2b152a", "#fa774b", "#f5b338", "#ffefa5"],
        "silhouette-cast": ["#181127", "#633451", "#cea779", "#ffdfaa"],
        "twist-loop": ["#132342", "#f29183", "#5ddfce", "#fff2bf"],
        "perspective-carpet": ["#0b1a30", "#2e6484", "#f0a357", "#fff2c0"],
        "folded-corners": ["#2a1a30", "#ce9b77", "#446e84", "#ffdfaa"],
        "prism-petals": ["#19173d", "#f59599", "#5eedda", "#fff3ba"],
        "tilted-planes": ["#152339", "#8f719d", "#64bcd5", "#ffe0ab"],
        "pixel-embers": ["#11132d", "#b45257", "#56b9e1", "#ffe7b1"],
        "cellular-reveal": ["#1a1b41", "#a872c8", "#63cbbd", "#fef3b7"],
        "chromatic-bleed": ["#24223e", "#fc6588", "#67b9fa", "#ffe6a8"],
        "prism-current": ["#68fff6", "#ea72ab", "#c4a5ff", "#e8e0a9"],
    }.get(mode, ["#63d6ff", "#e97dff", "#fff1a9", "#77f8d4"])
    timing = dict(source=source_type, lead_seconds=LEAD, tail_seconds=TAIL)
    if mode in ("light-relay", "accordion-fold"):
        timing = dict(source=source_type, lead_beats=.55, tail_beats=.48)
    if mode in HOLD_MODES:
        timing = dict(source=source_type, lead_beats=.55, tail_beats=.6, release_cue_names=["Release"])
    if mode in CLEAR_MODES:
        timing = dict(source=source_type, lead_beats=.55, tail_beats=.74, clear_cue_names=["Clean"])
    if mode in PAIRED_MODES:
        timing = dict(source=source_type, lead_beats=.55, release_cue_names=["Release"],
                      clear_cue_names=["Clean"], recovery_clock="beats")
    comparison = mode in COMPARISONS
    if mode in PULSE_MODES or comparison:
        timing["pulse_period_beats"] = .5
    shaped = dict(lead_curve=[[0, 0], [.46, .05], [.68, .25], [1, 1]],
                  recovery_curve=[[0, 0], [.55, .04], [.78, .25], [1, 1]])
    if mode == "pulse-swing":
        shaped = dict(pulse_swing=1/3)
    if mode == "pulse-rate-cues":
        shaped = dict(pulse_rate_cues={"Freeze": 0, "Double Time": 2})
    if mode in POSE_COMPARISONS:
        shaped = dict(pulse_pose_cues={"Steer": {"phase": .25, "end_cue": "Pose Lock"}})

    def settings(alignment):
        if mode == "pose-route":
            pose = dict(phase=.25, end_cue="Pose Lock")
            if alignment == "impact":
                pose.update(direction="forward", turns=1)
            return dict(timing, alignment="impact", pulse_pose_cues={"Steer": pose})
        if mode == "pulse-rate-ramp":
            change = (2 if alignment == "trigger" else
                      {"rate": 2, "end_cue": "Speed Lock", "easing": "smoothstep"})
            return dict(timing, alignment="impact", pulse_rate_cues={"Accelerate": change})
        if comparison:
            return dict(timing, alignment="impact", **(shaped if alignment == "impact" else {}))
        return dict(timing, alignment=alignment)

    renderer = COMPARISONS[mode][0] if comparison else mode
    if source_type == "beat":
        timing.update(grid=dict(every_beats=2))
    elif source_type == "peak":
        timing.pop("tail_seconds")
        timing.update(rejoin_grid={"every_beats": 1})
        lane = peak(recording, "Snare band", "snare_peak")
        lane["minimum_gap_seconds"] = 1.05
        peaks.append(lane)
    else:
        timing.update(cue_names=["Drop"])
    return [
        dict(
            base,
            layers=[
                dict(
                    id=EFFECT, type="sonic-visualiser", mode=renderer, bounds=[0, 0, *size],
                    palette=palette, seed=24,
                    spectrum=dict(file=pin(recording), bands=[[35, 180], [180, 1500], [1500, 9000]], gain=1.4),
                    peaks=peaks,
                    show_effect=dict(amount=.96, density=.59, beat_clock="source",
                                     reactive=mode not in {"pulse-rate-cues", "pulse-rate-ramp"},
                                     impact_timing=settings(alignment)),
                ),
            ],
        )
        for alignment in ALIGNMENTS
    ]


def timing_at(comp):
    return comp.frame_reports()[EFFECT]["show_effect"]["timing"]


def marker_strip(draw, w, y, frame, impacts, labels):
    """A source-frame ruler with static verified anchors and live playhead."""
    left, right = 14, w - 15
    span = right - left
    def xf(frame_index):
        return round(left + span * frame_index / (FRAMES - 1))

    draw.line((left, y + 31, right, y + 31), fill="#5e718e", width=1)
    for row, keys in enumerate((("anchor",), ("lead", "impact", "release", "clear"), ("lead", "impact", "release", "clear"))):
        row_y = y + 29 + 8 * row
        events = impacts[max(0, row - 1)]
        for event in events:
            for key in keys:
                value = event[f"{key}_frame"]
                if value is not None and 0 <= value < FRAMES:
                    x = xf(value)
                    draw.line((x, row_y - 3, x, row_y + 3), fill=COLORS[key], width=2)
    cursor = xf(frame)
    draw.line((cursor, y + 24, cursor, y + 50), fill="#edf5ff", width=1)
    legend_font = ImageFont.load_default(size=13)
    lx = left
    for key, label in (("anchor", "Anchor"), ("lead", "Effect start"), ("impact", "Impact"), ("release", "Release"), ("clear", "Clean")):
        draw.rectangle((lx, y + 62, lx + 3, y + 69), fill=COLORS[key])
        draw.text((lx + 9, y + 57), label, font=legend_font, fill="#c2d3e4")
        lx += round(legend_font.getlength(label)) + 23
    draw.text((left, y + 1), "Anchor   ·   " + "   ·   ".join(labels),
              font=ImageFont.load_default(size=14), fill="#edf5ff")


def write_video(root, path, projects, size, audio, rate, ffmpeg, ffprobe):
    panel_w, panel_h = size
    mode = path.parent.name
    comparison = mode in COMPARISONS
    labels = COMPARISONS[mode][1] if comparison else ("Start on hit", "Land on hit")
    screen = (2 * panel_w + GAP, panel_h + LABEL + FOOTER)
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "rawvideo", "-pixel_format", "rgb24",
        "-video_size", f"{screen[0]}x{screen[1]}", "-framerate", str(FPS), "-i", "-", "-i", str(audio),
        "-filter:a", f"atrim=start_sample={round(START*rate)}:end_sample={round(END*rate)},asetpts=PTS-STARTPTS",
        "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-threads", "3", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(path),
    ]
    paths = []
    for alignment, data in zip(ALIGNMENTS, projects, strict=True):
        f = root / f"{path.parent.name}-{path.stem}-{alignment}.json"
        write(f, data)
        paths.append(f)
    with ExitStack() as stack:
        comps = [stack.enter_context(closing(Compositor(Project.load(f), layer_cache=False))) for f in paths]
        observed = [defaultdict(dict) for _ in comps]
        # Frame numbers follow the source-clock sampler: use the first actual
        # renderable frame at or after each anchor, not floating-point rounding.
        times = [comps[0].context(f).source_seconds for f in range(FRAMES)]
        rows = []
        anchor_neighbors = set()
        # Pulse samples should include the frame immediately before, on,
        # and after each independently scheduled anchor, plus the iris hold.
        prior = None
        sample_hashes = {}
        panel_dir = root / f"{path.parent.name}-{path.stem}"
        panel_dir.mkdir()
        for frame, now in enumerate(times):
            panels = [comp.frame(frame)[0].convert("RGB") for comp in comps]
            reports = [timing_at(comp) for comp in comps]
            rows.append(reports)
            for j, report in enumerate(reports):
                if not report:
                    continue
                source_anchor = report["source_anchor_seconds"]
                hit = observed[j][source_anchor]
                if not hit:
                    hit.update(
                        source_anchor_seconds=source_anchor, source=report["source"],
                        impact_source_beat=report["impact_source_beat"], anchor=report["anchor"], target_beat=report["target_beat"], strength=report["strength"],
                        trigger_source_seconds=report["trigger_source_seconds"],
                        impact_source_seconds=report["impact_source_seconds"],
                        release_cue=report["release_cue"], release_frame=report["release_frame"],
                        clear_cue=report["clear_cue"], clear_frame=report["clear_frame"],
                        anchor_frame=next((f for f, sec in enumerate(times) if sec + 1e-9 >= source_anchor), None),
                        lead_frame=None, impact_frame=None,
                    )
                hit.setdefault(f'{report["phase"]}_observed_frame', frame)
                if report["phase"] == "lead" and hit["lead_frame"] is None:
                    hit["lead_frame"] = frame
                if report["phase"] == "impact":
                    require(report["impact_frame"] == frame, "Reported impact frame differs from rendered frame")
                    hit["impact_frame"] = frame
            strip = Image.new("RGB", (screen[0], panel_h), "#071120")
            for j, panel in enumerate(panels):
                require(panel.size == size, "Native panel size changed")
                strip.paste(panel, (j * (panel_w + GAP), 0))
            row_hashes = [sha256(p.tobytes()).hexdigest() for p in panels]
            if comparison or frame in anchor_neighbors or frame % 23 == 0:
                sample_hashes[frame] = row_hashes
            if any(row and row["phase"] == "impact" for row in reports):
                sample_hashes[frame] = row_hashes
                if prior is not None:
                    sample_hashes.setdefault(frame - 1, prior)
                anchor_neighbors.update((frame + 1, frame + round(LEAD * 0.65 * FPS)))
            prior = row_hashes
            strip.save(panel_dir / f"{frame:04d}.png", compress_level=1)
        matched = []
        for anchor in sorted(observed[0].keys() & observed[1].keys()):
            a, b = (obs[anchor] for obs in observed)
            if mode in POSE_COMPARISONS:
                require(a == b, "A pose lock changed an artwork landmark")
                f, clear = (b[key] for key in ("impact_frame", "clear_frame"))
                start = next(k for k, row in enumerate(rows) if row[1] and row[1]["pulse_pose_cue"] == "Steer")
                lock = next(k for k, row in enumerate(rows) if row[1] and row[1]["pulse_pose_locked"])
                require(rows[start][1]["pulse_pose_progress"] == 0
                        and rows[lock][1]["pulse_pose_end_source_seconds"] == POSE_CUES[1][0]
                        and rows[lock][1]["render_pulse_phase"] == .25
                        and rows[lock+1][1]["render_pulse_phase"] != .25
                        and all(rows[k][0]["pulse_phase"] == rows[k][1]["pulse_phase"] for k in range(start, clear)),
                        "The requested pose must land without changing the pulse clock")
                proof = dict(trigger=a, impact=b, differing_frame=lock,
                             pose_start_frame=start, pose_lock_frame=lock, pose_phase=.25)
                if mode == "pose-route":
                    left, right = rows[lock]
                    mid = (start + lock)//2
                    require(left["pulse_pose_locked"] and left["render_pulse_phase"] == right["render_pulse_phase"]
                            and right["pulse_pose_direction"] == "forward" and right["pulse_pose_turns"] == 1
                            and right["pulse_pose_travel"] >= 1
                            and sample_hashes[mid][0] != sample_hashes[mid][1]
                            and all(sample_hashes[k][0] == sample_hashes[k][1] for k in (f, start, lock, lock+1, clear)),
                            "Both routes must converge, but with different motion on the way")
                    proof.update(differing_frame=mid, routes=[
                        dict(direction=row["pulse_pose_direction"], turns=row["pulse_pose_turns"],
                             signed_travel=row["pulse_pose_travel"]) for row in (left, right)
                    ])
                else:
                    require(sample_hashes[lock][0] != sample_hashes[lock][1]
                            and all(sample_hashes[k][0] == sample_hashes[k][1] for k in (f, start, clear)),
                            "Steering must change pixels at the lock, not the start or clean cue")
                matched.append(proof)
                continue
            if mode == "pulse-rate-ramp":
                require(a == b, "A rate ramp changed an artwork landmark")
                f, clear = (b[key] for key in ("impact_frame", "clear_frame"))
                start = next(k for k, row in enumerate(rows) if row[1] and row[1]["pulse_rate_cue"] == "Accelerate")
                lock = next(k for k in range(start, clear) if rows[k][1]["pulse_rate_progress"] == 1.)
                require(rows[start][0]["pulse_rate"] == 2 and rows[start][1]["pulse_rate"] == 1
                        and rows[start][1]["pulse_rate_progress"] == 0
                        and rows[lock][1]["pulse_rate"] == 2
                        and rows[lock][1]["pulse_rate_end_source_seconds"] == RAMP_CUES[1][0]
                        and times[lock-1] < RAMP_CUES[1][0] <= times[lock] + 1e-9,
                        "Acceleration did not start and finish at the authored rate cues")
                middle = (start + lock)//2
                require(1 < rows[middle][1]["pulse_rate"] < 2
                        and sample_hashes[middle][0] != sample_hashes[middle][1]
                        and all(sample_hashes[k][0] == sample_hashes[k][1] for k in (f, start, clear)),
                        "The ramp must change the movement but not jump at the start cue")
                matched.append(dict(trigger=a, impact=b, differing_frame=middle, ramp_start_frame=start,
                                    speed_lock_frame=lock, middle_rate=rows[middle][1]["pulse_rate"]))
                continue
            if mode == "pulse-rate-cues":
                require(a == b, "A rate cue changed an artwork landmark")
                f, clear = (b[key] for key in ("impact_frame", "clear_frame"))
                freeze, resume = (next(k for k, row in enumerate(rows) if row[1] and row[1]["pulse_rate_cue"] == label)
                                  for _, label in RATE_CUES)
                phase = rows[freeze][1]["pulse_phase"]
                require(phase == rows[freeze][0]["pulse_phase"] and 0 < phase < 1
                        and all(rows[k][1]["pulse_phase"] == phase and rows[k][1]["pulse_rate"] == 0
                                for k in range(freeze, resume))
                        and rows[resume][1]["pulse_phase"] == phase and rows[resume][1]["pulse_rate"] == 2,
                        "The rate change did not retain its position through freeze and resume")
                require(all(sample_hashes[k][1] == sample_hashes[freeze][1] for k in range(freeze, resume+1))
                        and sample_hashes[resume+1][1] != sample_hashes[resume][1]
                        and sample_hashes[resume][0] != sample_hashes[resume][1]
                        and all(sample_hashes[k][0] == sample_hashes[k][1] for k in (f, clear)),
                        "The freeze and resume should preserve pixels until movement resumes")
                matched.append(dict(trigger=a, impact=b, differing_frame=resume, freeze_frame=freeze,
                                    resume_frame=resume, held_phase=phase))
                continue
            if mode == "pulse-swing":
                require(a == b, "Swing changed an artwork cue landmark")
                f, release, clear = (b[key] for key in ("impact_frame", "release_frame", "clear_frame"))
                wraps = [[n for n in range(f+1, release)
                          if rows[n][j]["pulse_phase"] < rows[n-1][j]["pulse_phase"]] for j in (0, 1)]
                left, right = wraps
                require(len(left) >= 2 and len(right) >= 2 and left[0] < right[0] < left[1] == right[1],
                        "Swing did not delay the offbeat and rejoin on the next beat")
                sample = left[0]
                require(sample_hashes[sample][0] != sample_hashes[sample][1]
                        and all(sample_hashes[k][0] == sample_hashes[k][1] for k in (f, clear)),
                        "Swing must change intermediate poses, not the impact or clear pixels")
                matched.append(dict(trigger=a, impact=b, differing_frame=sample,
                                    pulse_wraps={"straight": left, "swung": right}))
                continue
            if mode == "cue-curves":
                require(a == b, "A curve changed an artwork cue landmark")
                f, release, clear = (b[key] for key in ("impact_frame", "release_frame", "clear_frame"))
                proof = {"lead": (b["lead_frame"] + f) // 2, "tail": (release + clear) // 2}
                for phase, sample in proof.items():
                    left, right = rows[sample]
                    require(left["phase"] == right["phase"] == phase and left["progress"] == right["progress"]
                            and left["render_progress"] == left["progress"]
                            and right["render_progress"] < right["progress"]
                            and sample_hashes[sample][0] != sample_hashes[sample][1],
                            f"The {phase} curve was not visible between matching cues")
                require(all(sample_hashes[k][0] == sample_hashes[k][1] for k in (f, release, clear)),
                        "Curve endpoints did not retain the same pixels")
                matched.append(dict(trigger=a, impact=b, differing_frame=proof["tail"], shaped_samples=[
                    dict(phase=phase, frame=k, time_progress=rows[k][1]["progress"],
                         motion_progress=rows[k][1]["render_progress"]) for phase, k in proof.items()
                ]))
                continue
            if (a["impact_frame"] is not None and b["impact_frame"] is not None and b["lead_frame"] is not None
                    and b["impact_frame"] == b["anchor_frame"] and a["lead_frame"] == a["anchor_frame"]
                    and b["lead_frame"] < b["anchor_frame"] < a["impact_frame"]):
                f = b["impact_frame"]
                early = rows[f - 1][1]
                late = rows[f + 1][1]
                next_phase = "hold" if path.parent.name in HOLD_MODES | CLEAR_MODES | PAIRED_MODES else "tail"
                require(early and early["phase"] == "lead" and late and late["phase"] == next_phase,
                        "Impact did not occupy the single expected frame")
                # The untouched source can appear on BOTH panels at the hit:
                # the left iris has not closed yet, while the right has reopened.
                visual_proof = f + round(LEAD * 0.65 * FPS) if path.parent.name == "drop-iris" else f
                require(sample_hashes[visual_proof][0] != sample_hashes[visual_proof][1],
                        "Timing comparison did not change native pixels")
                matched.append(dict(trigger=a, impact=b, differing_frame=visual_proof))
        require(matched, f"No frame-verified paired impact for {path.parent.name}")
        # Prefer an unclipped anticipation and the strongest observed hit.
        matched.sort(key=lambda pair: (pair["impact"]["trigger_source_seconds"] < START,
                                       -pair["impact"]["strength"], pair["impact"]["impact_frame"]))
        poster_frame = matched[0]["differing_frame"]
        if path.parent.name == "drop-iris":
            baseline_project = root / f"{path.stem}-iris-baseline.json"
            write(baseline_project, dict(projects[0], layers=[]))
            with closing(Compositor(Project.load(baseline_project), layer_cache=False)) as untreated:
                for pair in matched:
                    frame = pair["impact"]["impact_frame"]
                    pixels = sha256(untreated.frame(frame)[0].convert("RGB").tobytes()).hexdigest()
                    require(sample_hashes[frame][1] == pixels, "Impact iris did not reopen to the original artwork")
            for pair in matched:
                pair["full_open_matches_original"] = True
        if path.parent.name in HOLD_MODES:
            reference = root / f"{path.stem}-hold-baseline.json"
            write(reference, dict(projects[1], layers=[]))
            with closing(Compositor(Project.load(reference), layer_cache=False)) as untreated:
                for pair in matched:
                    hit, release = pair["impact"]["impact_frame"], pair["impact"]["release_frame"]
                    require(release is not None and hit + 1 < release < FRAMES - 1, "Missing Release cue frame")
                    require(all(rows[n][1]["phase"] == "hold" for n in range(hit + 1, release)),
                            "The visual began recovering early")
                    require(rows[release][1]["phase"] == "release" and rows[release + 1][1]["phase"] == "tail",
                            "Recovery did not start on the Release cue")
                    end = rows[release][1]["rejoin_frame"]
                    require(end is not None and release < end < FRAMES, "Missing clean frame after recovery")
                    require(comps[1].frame(release - 1)[0].tobytes() != untreated.frame(release - 1)[0].tobytes()
                            and comps[1].frame(end)[0].tobytes() == untreated.frame(end)[0].tobytes(),
                            "The hold or clean return is not visible")
                    pair["release_verified_frame"] = release
                    pair["clean_return_frame"] = end
        if path.parent.name in CLEAR_MODES | PAIRED_MODES:
            reference = root / f"{path.stem}-clear-baseline.json"
            write(reference, dict(projects[1], layers=[]))
            with closing(Compositor(Project.load(reference), layer_cache=False)) as untreated:
                for pair in matched:
                    hit = pair["impact"]["impact_frame"]
                    release, end = pair["impact"]["release_frame"], pair["impact"]["clear_frame"]
                    require(hit + 1 < release < end < FRAMES, "Missing separate recovery and clean frames")
                    require(all(rows[n][1]["phase"] == "hold" for n in range(hit + 1, release)),
                            "The pose started clearing early")
                    require(rows[release][1]["phase"] == "release" and rows[end][1]["phase"] == "clear",
                            "The recovery window failed to land on its clear cue")
                    if path.parent.name in PAIRED_MODES:
                        require(rows[release][1]["release_cue"] == "Release"
                                and rows[release][1]["release_source_seconds"] == 21.3
                                and rows[end][1]["clear_cue"] == "Clean"
                                and rows[end][1]["clear_source_seconds"] == 21.9,
                                "The paired endpoint times do not match the authored cues")
                    if path.parent.name in PULSE_MODES:
                        held = [(n, rows[n][1]["pulse_phase"]) for n in range(hit, release)]
                        require(held[0] == (hit, 0.) and sum(b[1] < a[1] for a, b in zip(held, held[1:])) >= 2,
                                "The half-beat pulse did not cycle during the hold")
                        require(comps[1].frame(hit)[0].tobytes() != comps[1].frame(hit+5)[0].tobytes(),
                                "The beat-cycled artwork did not move during the hold")
                        pair["hold_pulse_samples"] = held
                    midtail = (release + end) // 2
                    clean = untreated.frame(end)[0].tobytes()
                    require(rows[midtail][1]["phase"] == "tail"
                            and comps[1].frame(midtail)[0].tobytes() != untreated.frame(midtail)[0].tobytes()
                            and comps[1].frame(end)[0].tobytes() == clean,
                            "The projected look did not clear to the original pixels")
                    pair["clean_return_frame"] = end
                    pair["release_verified_frame"] = release
        if path.parent.name in {"chromatic-shatter", "tape-splice"}:
            baseline_project = root / f"{path.parent.name}-{path.stem}-rejoin-baseline.json"
            write(baseline_project, dict(projects[0], layers=[]))
            with closing(Compositor(Project.load(baseline_project), layer_cache=False)) as untreated:
                for pair in matched:
                    hit = pair["impact"]["impact_frame"]
                    join = rows[hit][1]["rejoin_frame"]
                    if join is None or not hit + 1 < join < FRAMES:
                        continue
                    state = rows[join][1]
                    if state is None or state["phase"] != "rejoin":
                        continue
                    before = comps[1].frame(join - 1)[0].tobytes()
                    after = comps[1].frame(join)[0].tobytes()
                    require(before != untreated.frame(join - 1)[0].tobytes(),
                            "The artwork went clean too early before the rejoin")
                    require(after == untreated.frame(join)[0].tobytes(),
                            "The renderer did not restore original artwork at rejoin")
                    pair["clean_rejoin_frame"] = join
            require(any("clean_rejoin_frame" in pair for pair in matched), "No verified beat rejoin")
        for frame in sorted(sample_hashes, reverse=True)[::3]:
            actual = [sha256(c.frame(frame)[0].convert("RGB").tobytes()).hexdigest() for c in comps]
            require(actual == sample_hashes[frame], f"Backward seek at frame {frame} changed rendered pixels")
        for f, expected in zip(paths, sample_hashes[poster_frame], strict=True):
            with closing(Compositor(Project.load(f), layer_cache=False)) as cold:
                actual = sha256(cold.frame(poster_frame)[0].convert("RGB").tobytes()).hexdigest()
                require(actual == expected, "Cold seek changed rendered pixels")
        plot = tuple(tuple(obs.values()) for obs in observed)
        header = ImageFont.load_default(size=16)
        info = ImageFont.load_default(size=13)
        with Popen(command, stdin=PIPE) as encoder:
            try:
                for frame, now in enumerate(times):
                    present = Image.new("RGB", screen, "#101e33")
                    with Image.open(panel_dir / f"{frame:04d}.png") as strip:
                        present.paste(strip, (0, LABEL))
                    draw = ImageDraw.Draw(present)
                    for j, label in enumerate(labels):
                        off = 10 + j * (panel_w + GAP)
                        row = rows[frame][j]
                        phase = row["phase"] if row else "idle"
                        colors = {"lead": COLORS["lead"], "impact": COLORS["impact"], "tail": "#a9f4bb", "rejoin": "#a9f4bb",
                                  "release": COLORS["release"], "hold": "#ffcd75", "clear": COLORS["clear"]}
                        if phase == "impact":
                            draw.rectangle((off - 10, 0, off - 11 + panel_w, 2), fill=colors["impact"])
                        draw.text((off, 7), label, font=header, fill="#f0f6ff")
                        detail = f"F{frame:03d} · {now:06.3f}s · {phase.upper()}"
                        if mode in POSE_COMPARISONS and row:
                            state = "LOCK" if row["pulse_pose_locked"] else phase.upper()
                            detail = f'F{frame:03d} · {state} · {row["render_pulse_phase"]:.0%} pose'
                        if mode in {"pulse-rate-cues", "pulse-rate-ramp"} and row:
                            detail = f'F{frame:03d} · {row["pulse_rate"]:.2f}x · {row["pulse_phase"]:.0%} cycle'
                        if mode == "pulse-swing" and phase in ("lead", "hold", "release", "tail"):
                            detail = f'F{frame:03d} · {phase.upper()} · {row["pulse_phase"]:.0%} cycle'
                        if mode == "cue-curves" and phase in ("lead", "tail"):
                            detail = f'F{frame:03d} · {phase.upper()} · {row["render_progress"]:.0%} motion'
                        draw.text((off, 30), detail,
                                  font=info, fill=colors.get(phase, "#a1b7cb"))
                    marker_strip(draw, screen[0], LABEL + panel_h + 4, frame, plot, labels)
                    encoder.stdin.write(present.tobytes())
                    if frame == poster_frame:
                        present.save(path.with_suffix(".png"))
            except BaseException:
                encoder.kill()
                raise
            finally:
                encoder.stdin.close()
            require(encoder.wait() == 0, "Gallery FFmpeg encode failed")
        for f in panel_dir.iterdir():
            f.unlink()
        panel_dir.rmdir()
    audit_assets = {}
    if mode == "pose-route":
        stills = path.with_name(path.stem + "-stills")
        audit = inspect_artwork_cues(paths[1], layer_id=EFFECT, video=path, ffprobe=ffprobe,
                                    cue_stills=stills, cue_names=["Steer", "Pose Lock"], ffmpeg=ffmpeg)
        marks = {row["kind"]: row for row in audit["layers"][0]["marks"] if "pulse_pose" in row}
        landmark = matched[0]
        require(audit["exported_video"]["exact_frame_grid"]
                and marks["pose_start"]["frame"] == landmark["pose_start_frame"]
                and marks["pose_lock"]["frame"] == landmark["pose_lock_frame"]
                and marks["pose_lock"]["render_pulse_phase"] == landmark["pose_phase"]
                and all(row["status"] == "landed" and row["exported_video"]["status"] == "exact"
                        for row in marks.values()),
                "Exported pose audit disagrees with rendered landmarks")
        audit_name = path.stem + "-cues.json"
        write_artwork_cues(path.with_name(audit_name), audit)
        audit_assets = {"pose_audit": audit_name, "pose_stills": stills.name,
                        "pose_lock_still": next(row["file"] for row in audit["cue_stills"]["frames"]
                                                if row["frame"] == landmark["pose_lock_frame"])}
    return dict(
        **audit_assets, fps=FPS, frames=FRAMES, panel_size=size, composite_size=screen,
        verified_matches=matched, native_samples=sample_hashes, cold_and_backward_seek_verified=True,
        sha256=sha256(path.read_bytes()).hexdigest(),
        decoded_pcm_sha256=check_video(ffmpeg, ffprobe, path, screen, rate, duration=END - START),
    )


def gallery_html(source, clips):
    sections = []
    for mode, visits in clips.items():
        heading, _, description = MODES[mode]
        wide_proof = visits["widescreen"]["verified_matches"][0]
        players = "".join(
            f'<figure class="{aspect}"><figcaption>{aspect.capitalize()} panels</figcaption>'
            f'<video controls playsinline preload="none" aria-label="{heading}, {aspect}" '
            f'poster="{mode}/{aspect}.png" src="{mode}/{aspect}.mp4"></video>'
            f'<a href="{mode}/{aspect}.mp4">Open MP4</a>'
            + (f' · <a href="{mode}/{clip["pose_audit"]}">Export timing report</a>'
               f' · <a href="{mode}/{clip["pose_stills"]}/{clip["pose_lock_still"]}">Decoded pose-lock still</a>'
               f' · <a href="{mode}/{clip["pose_stills"]}/stills.json">Stills index</a>'
               if "pose_audit" in clip else "")
            + "</figure>"
            for aspect, clip in visits.items()
        )
        recovery = (f' The right panel holds until Release (frame {wide_proof["release_verified_frame"]}) '
                    f'and returns to the original artwork at Clean (frame {wide_proof["clean_return_frame"]}).'
                    if mode in PAIRED_MODES else "")
        if mode in COMPARISONS:
            if mode == "pose-route":
                recovery += (f' Both routes converge on the exact same pose at F{wide_proof["pose_lock_frame"]:03d}'
                             ' and continue together.')
            elif mode in POSE_COMPARISONS:
                recovery += (f' The right panel lands at 25% of the cycle at F{wide_proof["pose_lock_frame"]:03d}'
                             ' and keeps moving on the original pulse.')
            if mode == "pulse-rate-ramp":
                recovery += (f' The right panel accelerates from F{wide_proof["ramp_start_frame"]:03d}'
                             f' and reaches 2x at Speed Lock (F{wide_proof["speed_lock_frame"]:03d}).')
            if mode == "pulse-rate-cues":
                recovery += (f' The right panel holds one pose from F{wide_proof["freeze_frame"]:03d}'
                             f' through F{wide_proof["resume_frame"]:03d}, then moves at twice the rate.')
            if mode == "pulse-swing":
                wraps = wide_proof["pulse_wraps"]
                recovery += (f' First reset: straight F{wraps["straight"][0]:03d}, swung F{wraps["swung"][0]:03d}.'
                             f' Both reach the next beat at F{wraps["straight"][1]:03d}.')
            sections.append(f'<section id="{mode}"><h2>{heading}</h2><p>{description}</p>'
                            f'<p>Both panels land on frame {wide_proof["impact"]["impact_frame"]}.'
                            f'{recovery}</p>{players}</section>')
            continue
        sections.append(f'<section id="{mode}"><h2>{heading}</h2><p>{description}</p>'
                        f'<p>Example: the right panel lands on frame {wide_proof["impact"]["impact_frame"]}; '
                        f'the left panel lands on frame {wide_proof["trigger"]["impact_frame"]}.{recovery}</p>{players}</section>')
    def links(modes):
        return "".join(f'<li><a href="#{mode}">{escape(MODES[mode][0])}</a></li>' for mode in modes)

    newest = links(mode for mode in SPOTLIGHT if mode in clips)
    catalogue = links(mode for mode in clips if mode not in SPOTLIGHT)
    navigation = ('<nav aria-label="Artwork effect index">'
                  + (f'<h2>New effects</h2><ul>{newest}</ul>' if newest else "")
                  + (f'<details><summary>More effects</summary><ul>{catalogue}</ul></details>' if catalogue else "")
                  + '</nav>')
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>On the Hit | FrameRudiments</title>
<style>
body{{margin:auto;max-width:73rem;padding:1.5rem;background:#0b1122;color:#eaf0fd;font:1rem/1.55 system-ui}}
section{{margin:2rem 0}} figure{{margin:1.5rem 0}} video{{display:block;width:100%;background:#070b15}}
.portrait{{max-width:34rem}} a{{color:#9de7fa}}
nav{{padding:.75rem 1rem;background:#152137;border-radius:.4rem}} nav h2{{margin:0;font-size:1.1rem}}
nav ul{{display:flex;flex-wrap:wrap;gap:.35rem 1.1rem;padding:0;list-style:none}}
:target{{scroll-margin-top:1rem}}
</style>
<main><h1>On the Hit</h1>
<p>Same effect and music. Left: start the animation when the cue or hit arrives.
Right: start early and place the payoff on it. Pink marks the impact, green marks recovery, and orange marks a named clean frame.</p>
<p>Excerpt: <em>{escape(source["title"])}</em> by {escape(source["artist"])}.
Native renders at 60 fps. Analysis uses the estimated beat grid and filtered master bands, not isolated
stems. The Drop, Release and Clean cues are authored for this comparison. Neither treatment shifts the audio.</p>
{navigation}
{"".join(sections)}
<p><a href="evidence.json">Frame verification</a> · <a href="handoffs/">Artwork handoffs</a> · <a href="../">All visualisations</a></p></main></html>
"""


def run(output, local_master):
    ffmpeg, ffprobe = binaries()
    temporary_preflight(output.parent)
    output.mkdir()
    root = output / "inputs"
    audio, recording, _, _, clock, source = source_inputs(root, local_master, expanded_percussion=True)
    cues = root / "impact-cues.lrc"
    authored = sorted(((20.5, "Drop"), (21.3, "Release"), (21.9, "Clean"), *RATE_CUES, *RAMP_CUES, *POSE_CUES))
    cues.write_text("".join(f"[00:{seconds:06.3f}]{name}\n" for seconds, name in authored), encoding="utf-8")
    source.update(source_seconds=[START, END], cue_sha256=pin(cues)["sha256"],
                  marker_policy="first sampled source video frame at or after event")
    clips = {}
    rate = source["sample_rate"]
    for aspect, size in CASES.items():
        base = template(size, source, audio, clock, cues)
        base["audio"].update(start_sample=round(START * rate), end_sample=round(END * rate))
        base["background"] = demo_plate(root, aspect, size)
        for mode, (_, source_type, _) in MODES.items():
            projects = projects_for(base, size, recording, mode, source_type)
            clips.setdefault(mode, {})[aspect] = write_video(root, output / mode / f"{aspect}.mp4", projects,
                                                            size, audio, rate, ffmpeg, ffprobe)
    for mode, variants in clips.items():
        ww, pp = (variants[aspect]["verified_matches"] for aspect in CASES)
        require(ww == pp, f"{mode} timings changed across native aspect ratios")
    hashes = {r["decoded_pcm_sha256"] for variants in clips.values() for r in variants.values()}
    require(len(hashes) == 1, "Comparison soundtrack mismatch")
    write(output / "evidence.json", dict(schema="framerudiments.impact-effects.v1", status="passed",
                                         source=source, clips=clips))
    (output / "index.html").write_text(gallery_html(source, clips), encoding="utf-8")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--local-master", type=Path)
    args = parser.parse_args()
    run(args.output.resolve(), args.local_master)
