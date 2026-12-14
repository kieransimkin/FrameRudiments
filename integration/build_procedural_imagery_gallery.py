"""Build the procedural-imagery Pages demo using rendered compositor frames."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import json
import math
from array import array
from html import escape
from pathlib import Path
from random import Random
import subprocess
import sys
import wave
from tempfile import TemporaryDirectory

from dancerudiments_authoring.recording import Recording, RecordingClock, write_recording
from PIL import Image, ImageDraw, ImageFont

from framerudiments import CELLULAR_AUTOMATA, GEOMETRIC_FRACTAL_FAMILIES, Project
from framerudiments.bitmap_camera import DeepZoomBitmap
from framerudiments.compositor import Compositor
from framerudiments.demo import create_demo
from framerudiments.io import write_json
from framerudiments.voxel_fields import VOLUME_FRACTALS


FRACTALS = (
    ("Perpendicular Ship", "perpendicular_ship", {}),
    ("Celtic Mandelbar", "celtic_mandelbar", {}),
    ("Heart", "heart", {}),
    ("Sierpiński Triangle", "sierpinski_triangle", {}),
    ("Sierpiński Carpet", "sierpinski_carpet", {}),
    ("Cantor Dust", "cantor_dust", {"field_fractal_depth": 3}),
)
AUTOMATA = (
    ("Rule 30", "ca_elementary", {"field_ca_elementary_rule": 30}),
    ("Rule 90", "ca_elementary", {"field_ca_elementary_rule": 90}),
    ("Rule 110", "ca_elementary", {"field_ca_elementary_rule": 110, "field_ca_seed_mode": "random"}),
    ("Conway's Life", "ca_life", {}),
    ("HighLife", "ca_highlife", {}),
    ("Seeds", "ca_seeds", {"field_ca_density": .13}),
    ("Brian's Brain", "ca_brians_brain", {}),
    ("Cyclic / 6 states", "ca_cyclic", {"field_ca_seed_mode": "random"}),
    ("3D Life / oblique", "ca_life_3d", {"field_ca_density": .48}),
    ("3D Crystal / slice", "ca_crystal_3d", {"field_ca_view": "slice"}),
    ("3D Crystal / density", "ca_crystal_3d", {"field_ca_view": "density"}),
    ("3D Crystal / oblique", "ca_crystal_3d", {"field_ca_density": .23}),
)
NEW_FRACTALS = (
    ("Barnsley Fern", "barnsley_fern", {"field_fractal_depth": 7, "field_seed": 17}),
    ("Heighway Dragon", "dragon_curve", {"field_fractal_depth": 10, "field_fractal_stroke": 5}),
    ("Koch Snowflake", "koch_snowflake", {"field_fractal_depth": 4}),
    ("Vicsek Cross", "vicsek", {"field_fractal_depth": 4}),
)
NEW_AUTOMATA = (
    ("1D Ternary Totalistic 777", "ca_totalistic", {"field_ca_seed_mode": "random", "field_ca_density": .25}),
    ("1D Reversible Rule 90", "ca_reversible", {"field_ca_elementary_rule": 90}),
    ("2D Wireworld", "ca_wireworld", {}),
    ("2D Excitable Medium", "ca_excitable", {"field_ca_threshold": 1, "field_ca_states": 10}),
    ("3D Excitable / oblique", "ca_excitable_3d", {"field_ca_threshold": 1, "field_ca_states": 12}),
    ("3D Generations / density", "ca_generations_3d",
     {"field_ca_view": "density", "field_ca_density": .48, "field_ca_states": 8}),
)
BRANCHING_FRACTALS = (
    ("Lévy C Curve", "levy_c", {"field_fractal_depth": 9, "field_fractal_stroke": 4}),
    ("Hilbert Curve", "hilbert_curve", {"field_fractal_depth": 4, "field_fractal_stroke": 5}),
    ("Pythagoras Tree", "pythagoras_tree", {"field_fractal_depth": 8}),
    ("H-Tree", "h_tree", {"field_fractal_depth": 5, "field_fractal_stroke": 4}),
)
PROPAGATING_AUTOMATA = (
    ("1D Radius-two Parity", "ca_radius_two", {}),
    ("2D Margolus Rotation", "ca_margolus", {"field_ca_density": .63, "field_ca_boundary": "wrap"}),
    ("2D Immigration", "ca_immigration", {}),
    ("2D Langton's Ant", "ca_langton_ant", {"field_ca_ant_speed": 56,
                                          "field_ca_width": 88, "field_ca_height": 58, "field_ca_boundary": "wrap"}),
    ("3D Immigration", "ca_immigration_3d", {"field_ca_density": .42}),
    ("3D Parity / oblique", "ca_parity_3d", {"field_ca_seed_mode": "single",
                                         "field_ca_neighborhood": "orthogonal"}),
)
ORBIT_FRACTALS = (
    ("Buddhabrot / escape", "buddhabrot", {"field_fractal_depth": 7, "field_fractal_raster_size": 384}),
    ("Anti-Buddhabrot", "anti_buddhabrot", {"field_fractal_depth": 7, "field_fractal_raster_size": 384}),
    ("Sierpiński Pentagon", "sierpinski_pentagon", {"field_fractal_depth": 4}),
    ("Hexaflake", "hexaflake", {"field_fractal_depth": 4}),
)
AUTOMATA_TRANSPORT = (
    ("1D Stop-and-go Traffic", "ca_traffic", {"field_ca_seed_mode": "random", "field_ca_boundary": "wrap"}),
    ("2D Toom Majority", "ca_toom", {"field_ca_seed_mode": "random", "field_ca_density": .51}),
    ("2D Forest Fire", "ca_forest_fire", {"field_ca_seed_mode": "random", "field_ca_density": .65}),
    ("3D Forest Fire", "ca_forest_fire_3d", {"field_ca_neighborhood": "orthogonal",
                                           "field_ca_density": .73, "field_ca_fire_lightning": .002}),
    ("3D Voxel Majority", "ca_majority_3d", {"field_ca_density": .71, "field_ca_view": "density"}),
)
VOXEL_FRACTAL_DEMOS = (
    ("Menger Sponge", "menger_sponge", {"field_volume_detail": 2}),
    ("Sierpiński Tetrahedron", "sierpinski_tetrahedron", {"field_volume_detail": 3}),
    ("Mandelbulb / section", "mandelbulb", {"field_volume_view": "slice"}),
    ("Quaternion Julia", "quaternion_julia",
     {"field_volume_view": "density", "field_julia_c": [-.38, .56], "field_volume_julia_j": .13}),
)
REACTION_DEMOS = (
    ("2D Larger-than-Life", "ca_larger_than_life", {"field_ca_density": .58, "field_ca_seed_mode": "random"}),
    ("3D Brian's Brain", "ca_brians_brain_3d", {"field_ca_density": .39, "field_ca_neighborhood": "orthogonal"}),
    ("2D Reaction–Diffusion", "ca_reaction_diffusion",
     {"field_ca_width": 72, "field_ca_height": 56, "field_ca_boundary": "wrap", "field_ca_reaction_spots": 7}),
    ("3D Reaction–Diffusion", "ca_reaction_diffusion_3d",
     {"field_ca_view": "density", "field_ca_boundary": "wrap", "field_ca_reaction_spots": 9, "field_gamma": .68}),
)
FOLDED_VOLUME_DEMOS = (
    ("Volume Cantor Dust", "cantor_dust_3d", {"field_volume_detail": 3}),
    ("Vicsek Corner Sponge", "vicsek_sponge", {"field_volume_detail": 3}),
    ("Mandelbox / lit surface", "mandelbox", {"field_volume_view": "surface", "field_volume_box_scale": -1.82}),
    ("Julia Bulb / density", "julia_bulb",
     {"field_volume_view": "density", "field_julia_c": [-.54, .35], "field_volume_julia_j": .28}),
)
ROTATING_LATTICE_DEMOS = (
    ("1D Reaction History", "ca_reaction_diffusion_1d",
     {"field_ca_boundary": "wrap", "field_ca_width": 88, "field_ca_reaction_spots": 4}),
    ("3D Margolus Blocks", "ca_margolus_3d",
     {"field_ca_view": "surface", "field_ca_density": .56, "field_ca_boundary": "wrap"}),
    ("3D Cyclic Waves", "ca_cyclic_3d",
     {"field_ca_view": "surface", "field_ca_seed_mode": "random", "field_ca_density": .7}),
)
GASKET_FRACTALS = (
    ("Halley Root Basins", "halley", {"field_newton_degree": 5}),
    ("Cross Sponge", "cross_sponge", {"field_scale": [144, 144], "field_volume_detail": 3, "field_volume_view": "surface"}),
    ("Sierpiński Octahedron", "sierpinski_octahedron", {"field_scale": [144, 144], "field_volume_detail": 2}),
)
AUTHORED_LATTICES = (
    ("Authored Life Glider", "ca_life", {"field_scale": [360, 250], "field_offset": [55, 15],
                                     "field_ca_initial": [[9, 8, 1], [10, 9, 1],
                                                          [8, 10, 1], [9, 10, 1], [10, 10, 1]]}),
    ("Reversible Ternary", "ca_reversible_ternary", {"field_ca_totalistic_rule": 857,
                                                  "field_ca_initial": [[35, 1], [43, 2], [50, 1]]}),
    ("2D Day & Night", "ca_day_night", {"field_ca_seed_mode": "random", "field_ca_density": .53}),
    ("2D Life Without Death", "ca_life_without_death",
     {"field_ca_initial": [[16, 12, 1], [17, 12, 1], [17, 13, 1], [18, 13, 1], [18, 14, 1]]}),
    ("3D Growth Lattice", "ca_growth_3d", {"field_ca_neighborhood": "orthogonal",
                                         "field_ca_density": .55, "field_ca_birth_mask": 1 << 2}),
)
CHOREOGRAPHED = (
    ("Julia / four-beat orbit", "julia", dict(
        field_scale=[56, 56], field_julia_iterations=48, field_julia_orbit_radius=.24,
        field_choreography=dict(tracks=[
            dict(property="field_julia_phase", period_beats=4, keyframes=[[0, -1], [1, 1]]),
            dict(property="field_julia_zoom", period_beats=1, keyframes=[[0, 1.22], [.72, .94], [1, 1.22]]),
        ]))),
    ("Life / bass-hit gliders", "ca_life", dict(
        field_ca_width=24, field_ca_height=16, field_ca_initial=[],
        field_choreography=dict(automaton=dict(step_beats=.125, steps=32, inputs=[
            dict(signal=dict(motion=dict(kind="analysis", axes=["bass_peak"], interpolate=False),
                             axis="level", threshold=.6, release=-.4, fire_at_start=True, cooldown_beats=.25),
                 cells=[[10, 4, 1], [11, 5, 1], [9, 6, 1], [10, 6, 1], [11, 6, 1]]),
        ])))),
    ("3D reaction / native motion", "ca_reaction_diffusion_3d", dict(
        field_ca_width=25, field_ca_height=25, field_ca_depth=23, field_ca_view="density",
        field_ca_initial=[], field_gamma=.45, field_contrast=2.3,
        field_choreography=dict(automaton=dict(step_beats=1/64, steps=256, inputs=[
            dict(signal=dict(motion=dict(kind="named", pattern="circle", rate=.5),
                             axis="x", fire_at_start=True, threshold=.65, release=-.55),
                 cells=[[10 + x, 10 + y, 9 + z, 1] for x in range(5) for y in range(5) for z in range(5)]),
            dict(beats=[1, 3], cells=[[15 + x, 14 + y, 8 + z, 1]
                                     for x in range(4) for y in range(4) for z in range(5)]),
        ])))),
)
SWUNG_SCORE = (
    ("Halley / swung accents", "halley", dict(
        field_scale=[118, 118], field_newton_degree=4,
        field_choreography=dict(tracks=[
            dict(property="field_newton_rotation", period_beats=1, swing=1/3, playback="ping_pong",
                 keyframes=[[0, -.22], [.5, 0], [1, .22]], interpolation="smoothstep"),
            dict(property="field_gamma", period_beats=1, swing=1/3, accents=[1, .25, 1, 0],
                 keyframes=[[0, 1], [.5, .43], [1, 1]], interpolation="smoothstep"),
        ]))),
    ("Wireworld / swung pulses", "ca_wireworld", dict(
        field_ca_width=28, field_ca_height=16,
        field_ca_initial=[[i, y, 1] for y in (5, 10) for i in range(2, 26)],
        field_choreography=dict(automaton=dict(step_beats=.5, swing=1/3, steps=12, mode="hold", inputs=[
            dict(grid=dict(every_beats=1, accents=[1, 0]), cells=[[5, 5, 2], [4, 5, 3]]),
            dict(grid=dict(every_beats=.5, swing=1/3, accents=[0, 1, 0, .5]), cells=[[7, 10, 2], [6, 10, 3]]),
        ])))),
    ("Life / reset on the drop", "ca_life", dict(
        field_ca_width=24, field_ca_height=16, field_ca_initial=[],
        field_choreography=dict(restart=dict(cue_labels=["score-drop"]), tracks=[
            dict(property="field_scale.x", period_beats=4, keyframes=[[0, 140], [.5, 200], [1, 140]]),
        ], automaton=dict(step_beats=.25, steps=16, inputs=[
            dict(beats=[0], cells=[[8, 4, 1], [9, 5, 1], [7, 6, 1], [8, 6, 1], [9, 6, 1]]),
            dict(cue_labels=["score-drop"], cells=[[16, 6, 1], [15, 7, 1], [15, 8, 1], [16, 8, 1], [17, 8, 1]]),
            dict(cue_labels=["score-drop"], offset_beats=.5,
                 cells=[[10, 5, 1], [11, 6, 1], [9, 7, 1], [10, 7, 1], [11, 7, 1]]),
        ])))),
)
SECTION_SCORE = (
    ("Julia / palette crossfade", "julia", dict(
        field_scale=[60, 60], field_julia_iterations=48, field_julia_orbit_radius=.18,
        field_choreography=dict(
            tracks=[dict(property="field_julia_phase", period_beats=4, keyframes=[[0, -1], [1, 1]])],
            sections=[dict(cue_labels=["score-drop"], duration_beats=1.75,
                           fade_in_beats=.35, fade_out_beats=.35, values={
                               "field_palette.violet.color.r": 245,
                               "field_palette.violet.color.b": 71,
                               "field_palette.mint.color.g": 133,
                               "field_palette.mint.color.b": 80,
                               "field_julia_zoom": 1.45,
                           })]))),
    ("Halley / family cut", "halley", dict(
        field_scale=[120, 120], field_newton_degree=5,
        field_choreography=dict(
            tracks=[dict(property="field_newton_rotation", period_beats=4,
                         keyframes=[[0, -.14], [.5, .14], [1, -.14]])],
            sections=[dict(cue_labels=["score-drop"], duration_beats=1.5,
                           values=dict(field_type="newton", field_newton_degree=7, field_invert=True))]))),
    ("3D crystal / camera change", "ca_crystal_3d", dict(
        field_ca_width=28, field_ca_height=24, field_ca_depth=18, field_ca_view="surface",
        field_ca_density=.55, field_scale=[123, 123],
        field_choreography=dict(
            automaton=dict(step_beats=.125, steps=32, mode="hold"),
            tracks=[dict(property="field_volume_azimuth", period_beats=4, keyframes=[[0, -25], [1, 32]])],
            sections=[dict(cue_labels=["score-drop"], duration_beats=1.75, fade_in_beats=.5,
                           fade_out_beats=.25,
                           values=dict(field_ca_view="slice", field_ca_slice=.63, field_gamma=.55))]))),
)
RULE_SCORE = (
    ("1D / Rule 90 to Rule 110", "ca_elementary", dict(
        field_ca_width=81, field_ca_height=32, field_ca_boundary="wrap",
        field_ca_initial=[[24, 1], [41, 1], [62, 1]], field_ca_elementary_rule=90,
        field_choreography=dict(automaton=dict(step_beats=1/16, steps=64, mode="hold", rule_changes=[
            dict(cue_labels=["score-drop"], values=dict(field_ca_elementary_rule=110)),
            dict(beats=[3], values=dict(field_ca_elementary_rule=None)),
        ])))),
    ("2D Life / pause then resume", "ca_life", dict(
        field_ca_width=20, field_ca_height=16, field_ca_initial=[
            [4, 3, 1], [5, 4, 1], [3, 5, 1], [4, 5, 1], [5, 5, 1],
            [14, 9, 1], [14, 10, 1], [14, 11, 1],
        ],
        field_choreography=dict(automaton=dict(step_beats=.25, steps=24, mode="hold", rule_changes=[
            dict(cue_labels=["score-drop"], values=dict(field_ca_birth_mask=0, field_ca_survival_mask=511)),
            dict(beats=[3], values=dict(field_ca_birth_mask=None, field_ca_survival_mask=None)),
        ])))),
    ("3D Gray–Scott / new rates", "ca_reaction_diffusion_3d", dict(
        field_ca_width=25, field_ca_height=22, field_ca_depth=18,
        field_ca_view="density", field_gamma=.72, field_ca_boundary="wrap",
        field_ca_initial=[[cx + x, cy + y, 9 + z, 1] for cx, cy in ((7, 8), (16, 14))
                          for x in range(-3, 4) for y in range(-3, 4) for z in range(-3, 4)
                          if x*x + y*y + z*z <= 9],
        field_choreography=dict(automaton=dict(step_beats=1/32, steps=128, mode="hold", rule_changes=[
            dict(cue_labels=["score-drop"], values=dict(field_ca_feed=.053, field_ca_kill=.056,
                                                       field_ca_diffusion_u=.11)),
        ])))),
)
def trap_study(shape, prop, low, high, **settings):
    return dict(field_trap_shape=shape, field_trap_mix=.94, field_trap_width=.21, field_gamma=.55,
                field_choreography=dict(tracks=[
                    dict(property=prop, period_beats=2, interpolation="smoothstep",
                         keyframes=[[0, low], [.5, high], [1, low]])
                ]), **settings)


ORBIT_TRAP_STUDIES = (
    ("Mandelbrot / point", "mandelbrot", trap_study(
        "point", "field_trap_center.x", -.48, .51, field_scale=[55, 55], field_trap_center=[0, .4])),
    ("Julia / circle", "julia", trap_study(
        "circle", "field_trap_radius", .28, .7, field_scale=[60, 60], field_julia_iterations=46,
        field_julia_c=[-.76, .16], field_trap_center=[.22, .1], field_trap_detail="bands", field_trap_bands=2)),
    ("Tricorn / cross", "tricorn", trap_study(
        "cross", "field_trap_rotation", -.24, .13, field_scale=[59, 59], field_trap_center=[.28, .17],
        field_trap_detail="bands", field_trap_bands=1.4)),
    ("Newton / box", "newton", trap_study(
        "box", "field_trap_rotation", -.2, .27, field_scale=[89, 89], field_newton_iterations=37,
        field_trap_radius=.54, field_trap_detail="bands", field_trap_bands=1.5, field_trap_combine="max")),
    ("Halley / diamond", "halley", trap_study(
        "diamond", "field_trap_radius", .35, .93, field_scale=[86, 86], field_newton_degree=5,
        field_trap_region="resolved", field_trap_center=[-.12, .13], field_trap_detail="hit_time")),
    ("Burning Ship / line", "burning_ship", trap_study(
        "line", "field_trap_rotation", -.26, .1, field_scale=[59, 59], field_trap_center=[.22, -.28],
        field_trap_detail="bands", field_trap_bands=1.2, field_trap_region="unresolved")),
    ("Celtic / segment", "celtic", trap_study(
        "segment", "field_trap_rotation", -.28, .14, field_scale=[55, 55], field_trap_center=[-.18, .25],
        field_trap_radius=.42, field_trap_detail="hit_time")),
    ("Buffalo / spiral", "buffalo", trap_study(
        "spiral", "field_trap_rotation", -.35, .38, field_scale=[56, 56], field_trap_center=[.19, .22],
        field_trap_radius=.48, field_trap_detail="bands", field_trap_bands=2.6)),
)
def planar_study(prop, low, high, **settings):
    data = dict(field_scale=[71, 71], field_fractal_iterations=64, field_gamma=.6,
                field_choreography=dict(tracks=[
                    dict(property=prop, period_beats=2, interpolation="smoothstep",
                         keyframes=[[0, low], [.5, high], [1, low]])
                ]))
    data.update(settings)
    return data


PLANAR_MAP_STUDIES = (
    ("Magnet I / parameter", "magnet_i", planar_study(
        "field_fractal_zoom", .8, 1.32, field_fractal_escape_radius=24, field_fractal_center=[-.12, 0])),
    ("Magnet I / Julia", "magnet_i_julia", planar_study(
        "field_map_constant.y", -.21, .19, field_map_constant=[1.36, 0],
        field_trap_shape="circle", field_trap_radius=.61, field_trap_center=[.2, .1],
        field_trap_combine="max", field_trap_mix=.7, field_fractal_escape_radius=24)),
    ("Magnet II / parameter", "magnet_ii", planar_study(
        "field_fractal_rotation", -.11, .11, field_fractal_escape_radius=24, field_fractal_center=[.45, .32])),
    ("Magnet II / Julia", "magnet_ii_julia", planar_study(
        "field_map_constant.x", 1.56, 1.9, field_map_constant=[1.73, .2], field_fractal_escape_radius=24,
        field_trap_shape="cross", field_trap_center=[.32, .23], field_trap_detail="bands",
        field_trap_bands=1.6, field_trap_mix=.62)),
    ("Phoenix / parameter", "phoenix", planar_study(
        "field_phoenix_feedback.x", -.69, -.24, field_fractal_center=[-.07, .15],
        field_phoenix_feedback=[-.5, .14], field_scale=[75, 75])),
    ("Phoenix / Julia", "phoenix_julia", planar_study(
        "field_map_constant.x", .505, .585, field_map_constant=[.56667, 0], field_scale=[87, 87],
        field_fractal_rotation=.5, field_phoenix_feedback=[-.5, 0], field_trap_shape="segment",
        field_trap_center=[.31, -.21], field_trap_radius=.38, field_trap_mix=.55)),
    ("Spider / parameter", "spider", planar_study(
        "field_spider_memory", .33, .7, field_scale=[80, 80], field_fractal_center=[.08, .03])),
    ("Spider / Julia", "spider_julia", planar_study(
        "field_map_constant.y", -.15, .24, field_map_constant=[-.32, .11], field_scale=[67, 67],
        field_trap_shape="spiral", field_trap_radius=.48, field_trap_detail="bands",
        field_trap_bands=1.1, field_trap_mix=.42)),
)
def volume_study(prop, low, high, **settings):
    data = dict(field_scale=[118, 118], field_gamma=.68,
                field_choreography=dict(tracks=[
                    dict(property=prop, period_beats=2, interpolation="smoothstep",
                         keyframes=[[0, low], [.5, high], [1, low]])
                ]))
    data.update(settings)
    return data


VOLUME_STUDIES = (
    ("Quaternion Mandelbrot", "quaternion_mandelbrot", volume_study(
        "field_volume_julia_section", 0, .36, field_volume_view="surface", field_volume_elevation=14,
        field_volume_azimuth=34, field_volume_iterations=28)),
    ("Folded bulb / rotation", "burning_bulb", volume_study(
        "field_volume_azimuth", -36, 44, field_volume_view="surface", field_volume_elevation=18)),
    ("Folded Julia / swept slice", "burning_julia_bulb", volume_study(
        "field_volume_slice", .24, .72, field_volume_view="slice", field_volume_section_mode="linear",
        field_volume_azimuth=31, field_volume_elevation=21, field_julia_c=[-.68, .12])),
    ("Gyroid / changing phase", "gyroid_lattice", volume_study(
        "field_volume_lattice_phase", -.8, .85, field_volume_view="density", field_volume_azimuth=38,
        field_volume_elevation=14, field_volume_lattice_frequency=1.42, field_volume_lattice_octaves=2)),
    ("Schwarz P / tilted slab", "schwarz_p_lattice", volume_study(
        "field_volume_slice", .24, .71, field_volume_view="slice", field_volume_section_mode="slab_mean",
        field_volume_slab_thickness=.18, field_volume_azimuth=32, field_volume_elevation=19,
        field_volume_section_roll=21, field_volume_lattice_frequency=1.65, field_volume_lattice_thickness=.36)),
    ("Schwarz D / lit surface", "schwarz_d_lattice", volume_study(
        "field_volume_azimuth", -36, 42, field_volume_view="surface", field_volume_elevation=27,
        field_volume_lattice_frequency=1.35, field_volume_lattice_thickness=.24, field_volume_lattice_octaves=2)),
    ("3D Life / rolling slab", "ca_life_3d", volume_study(
        "field_volume_section_roll", -54, 54, field_ca_view="slice", field_volume_section_mode="slab_max",
        field_volume_slab_thickness=.26, field_volume_azimuth=34, field_volume_elevation=17,
        field_ca_generation=4, field_ca_density=.49)),
    ("3D reaction / slab sweep", "ca_reaction_diffusion_3d", volume_study(
        "field_ca_slice", .24, .72, field_ca_view="slice", field_volume_section_mode="slab_max",
        field_volume_slab_thickness=.19, field_volume_azimuth=31, field_volume_elevation=17,
        field_ca_initial=[[11+x, 11+y, 8+z, 1] for x in range(-4, 5) for y in range(-4, 5)
                          for z in range(-4, 5) if x*x+y*y+z*z <= 16],
        field_ca_generation=105)),
)
CAMERA_STUDIES = (
    ("Mandelbrot / deep flight", "mandelbrot", dict(
        field_scale=[65, 65], field_fractal_iterations=132, field_gamma=.56, field_fractal_orbit_radius=0,
        field_camera_timeline=dict(clock="beat", keyframes=[
            dict(at=0, pan=[0, 0], zoom=1, easing="ease_in"), dict(at=2, pan=[-.244, .133], zoom=3.4),
            dict(at=5, pan=[-.24364, .1318], zoom=24, easing="linear"),
            dict(at=8, pan=[-.243644, .131826], zoom=150),
        ]))),
    ("Julia / peaks and sway", "julia", dict(
        field_scale=[60, 60], field_julia_iterations=51, field_julia_c=[-.76, .156],
        field_trap_shape="circle", field_trap_radius=.5, field_trap_detail="bands", field_trap_mix=.64,
        field_trap_center=[.18, .15],
        field_camera_timeline=dict(clock="beat", mode="ping_pong", keyframes=[
            dict(at=0, pan=[-.22, .06], zoom=1.4), dict(at=2, pan=[.21, -.13], zoom=2.5),
            dict(at=4, pan=[-.04, .17], zoom=3.3),
        ]))),
    ("Raster / CRT pullback", "constant", dict()),
)


def install_camera_study(data, field, directory):
    if field == "constant":
        data["effect_graph"] = {"nodes": [
            {"id": "frame", "type": "source"},
            {"id": "raster", "type": "raster_effect", "inputs": ["frame"], "raster_type": "crt"},
            {"id": "cam", "type": "viewport_camera", "inputs": ["raster"], "field_camera_border": "clamp",
             "field_camera_timeline": {"clock": "beat", "keyframes": [
                 {"at": 0, "pan": [0, .16], "zoom": 2.4}, {"at": 4, "pan": [-.1, .05], "zoom": 1.6},
                 {"at": 8, "pan": [0, 0], "zoom": 1},
             ]}},
        ], "output": "cam"}
        data["effect_graph_controls"] = [dict(node="cam", property="field_camera_drift.x", axis="x",
             range=[-.025, .025], motion=dict(kind="named", pattern="sway"))]
    elif field == "julia":
        asset = directory / "choreography-peaks.json"
        ref = dict(path=asset.name, sha256=hashlib.sha256(asset.read_bytes()).hexdigest())
        data["effect_graph_controls"] = [
            dict(node="field", property="field_camera_zoom", motion=dict(
                kind="analysis", file=ref, axes=["bass_peak"], interpolate=False,
                source_sha256=data["audio"]["source"]["sha256"],
                response="pulse", threshold=.25, release_seconds=.18),
                axis="value", combine="multiply", range=[1, 1.38]),
            dict(node="field", property="field_camera_drift.y", axis="x", range=[-.06, .06],
                 motion=dict(kind="named", pattern="sway")),
        ]


BITMAP_STUDIES = (("Native source tiles", "bitmap_camera", {}),
                  ("Magnified preview", "viewport_camera", {}))


def install_bitmap_study(data, kind, directory, font):
    # Small deterministic fixture: the real Roman mosaic is not a CI download.
    width, height = WIDTH * 16, HEIGHT * 16
    plate = Image.new("RGB", (width, height), "#08172a")
    draw = ImageDraw.Draw(plate)
    random = Random(72)
    for _ in range(10500):
        x = random.randrange(width)
        y = random.randrange(height)
        dot = random.randrange(1, 8)
        color = random.choice(("#255574", "#285854", "#4c3561", "#237268", "#635039"))
        draw.ellipse((x, y, x+dot, y+dot), fill=color)
    cx, cy = 3*width//5, 3*height//7
    for radius in range(46, 390, 17):
        draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), outline="#46a6aa", width=2)
    draw.rectangle((cx-55, cy-36, cx+55, cy+36), fill="#142035", outline="#fac379")
    draw.text((cx, cy), "ORION  01", font=ImageFont.truetype(str(font), 16),
              fill="#fff8db", anchor="mm")
    manifest = directory / "navigation.dzi"
    manifest.write_text('<Image TileSize="256" Overlap="0" Format="png">'
                        f'<Size Width="{width}" Height="{height}"/></Image>', encoding="utf-8")
    bitmap = DeepZoomBitmap(manifest)
    for level in range(bitmap.max_level+1):
        w, h = bitmap.level_size(level)
        small = plate.resize((w, h), Image.Resampling.BOX)
        for y in range(0, h, 256):
            for x in range(0, w, 256):
                tile = bitmap.root / bitmap.tile_name(level, x//256, y//256)
                tile.parent.mkdir(parents=True, exist_ok=True)
                small.crop((x, y, min(x+256, w), min(y+256, h))).save(tile)
    src = dict(id="frame", type="source")
    base = dict(id="plate", type="bitmap_camera", inputs=["frame"], bitmap_manifest=manifest.name)
    timeline = dict(clock="output_seconds", keyframes=[
        dict(at=.15, pan=[0, 0], zoom=1),
        dict(at=2.55, pan=[cx/width-.5, cy/height-.5], zoom=bitmap.native_zoom((WIDTH, HEIGHT))),
    ])
    if kind == "bitmap_camera":
        base["field_camera_timeline"] = timeline
        data["effect_graph"] = dict(nodes=[src, base], output="plate")
    else:
        view = dict(id="cam", type="viewport_camera", inputs=["plate"], field_camera_timeline=timeline)
        data["effect_graph"] = dict(nodes=[src, base, view], output="cam")
    data["effect_graph_controls"] = []


SPACE_STUDIES = (("Perspective across distance layers", "space_flight", {}),)


def install_space_study(data, directory):
    random = Random(113)
    colour = ("#cce7ff", "#eca976", "#aacfc3", "#e8c585")
    rows = []
    for index in range(450):
        nearby = index < 190
        depth = dict(distance_pc=random.uniform(14, 410)) if nearby else dict(redshift=random.uniform(.1, 2.0))
        rows.append(dict(id=str(index), source="fixture", ra=(10+random.uniform(-1.6, 1.6)),
                         dec=random.uniform(-1.2, 1.2), kind="parallax" if nearby else "specz",
                         diameter_arcsec=random.uniform(16, 110), colour=random.choice(colour),
                         brightness=random.uniform(.45, 1.), **depth))
    survey = directory/"synthetic-space.json"
    write_json(survey, dict(schema="framerudiments.space-survey.v1", center=[10, 0],
                            sources={"fixture": "Generated example; not astronomical observations"},
                            objects=rows))
    data["effect_graph"] = {"nodes": [
        dict(id="frame", type="source"),
        dict(id="flight", type="space_flight", inputs=["frame"], space_fov=2.1,
             space_survey=dict(path=survey.name, sha256=hashlib.sha256(survey.read_bytes()).hexdigest()),
             space_timeline=dict(clock="output_seconds", keyframes=[
                 dict(at=0, space_z=0, space_x=0),
                 dict(at=1.2, space_z=1.2, space_x=.018, space_roll=-5, space_fov=3.2),
                 dict(at=2.6, space_z=15.6, space_x=-.04, space_roll=10, space_fov=12),
             ])),
    ], "output": "flight"}
    data["effect_graph_controls"] = []


PALETTE = [
    {"id": "ink", "position": 0, "color": "#071124"},
    {"id": "violet", "position": .15, "color": "#6d36c3"},
    {"id": "mint", "position": .5, "color": "#2ef1c4"},
    {"id": "gold", "position": .82, "color": "#ffb753"},
    {"id": "paper", "position": 1, "color": "#fff8db"},
]
WIDTH, HEIGHT, FPS, FRAME_COUNT = 192, 128, 15, 30


def control(prop, pattern, span):
    return {"id": prop, "node": "field", "property": prop, "axis": "x",
            "motion": {"kind": "named", "pattern": pattern}, "range": span}


def config(original, field, settings):
    data = deepcopy(original.data)
    data.update(width=WIDTH, height=HEIGHT, fps=FPS, title=field)
    data["fps_reason"] = "Synthetic gallery preview."
    data["render_quality"] = {"enabled": False}
    node = {
        "id": "field", "type": "procedural_field", "inputs": ["frame"], "field_type": field,
        "field_output": "color", "field_palette": PALETTE,
    }

    if field.startswith("ca_"):
        is_1d = CELLULAR_AUTOMATA[field] == 1
        node.update(field_seed=7, field_ca_width=88 if is_1d else 36,
                    field_ca_height=56 if is_1d else 30, field_ca_depth=18)
        generation_span = [56, 136] if is_1d else [0, 16] if field == "ca_generations_3d" else [0, 30]
        generation_span = {"ca_langton_ant": [2, 365], "ca_immigration_3d": [0, 14],
                           "ca_parity_3d": [0, 18]}.get(field, generation_span)
        if field.startswith("ca_reaction_diffusion"):
            generation_span = [0, 385]
        elif field in {"ca_brians_brain_3d", "ca_growth_3d"}:
            generation_span = [0, 12]
        controls = [control("field_ca_generation", "akwf_round_saw", generation_span)]
        if field in {"ca_margolus_3d", "ca_cyclic_3d"}:
            controls.append(control("field_volume_azimuth", "sway", [-38, 38]))
        if settings.get("field_ca_view") == "slice":
            controls.append(control("field_ca_slice", "lfo_breathe", [.27, .72]))
    elif field == "halley":
        node.update(field_scale=[105, 105], field_newton_iterations=33)
        controls = [control("field_newton_phase", "akwf_round_saw", [-1, 1]),
                    control("field_newton_rotation", "sway", [-.13, .13])]
    elif field in VOLUME_FRACTALS:
        node.update(field_scale=[119, 119], field_volume_size=43, field_volume_detail=3)
        controls = [control("field_fractal_rotation", "sway", [-.16, .16]),
                    control("field_fractal_zoom", "lfo_breathe", [.94, 1.18])]
        if settings.get("field_volume_view") == "slice":
            controls.append(control("field_volume_slice", "lfo_breathe", [.24, .73]))
        if field == "quaternion_julia":
            controls.append(control("field_volume_julia_section", "sway", [-.25, .25]))
    else:
        geometric = field in GEOMETRIC_FRACTAL_FAMILIES
        node.update(field_scale=[114, 114] if geometric else [49, 49],
                    field_fractal_depth=5, field_fractal_iterations=48,
                    field_fractal_orbit_radius=.12 if geometric else .2, field_gamma=.4)
        controls = [control("field_fractal_phase", "akwf_round_saw", [-1, 1]),
                    control("field_fractal_rotation", "sway", [-.11, .11]),
                    control("field_fractal_zoom", "lfo_breathe", [.9, 1.32])]
    if field == "pythagoras_tree":
        controls.append(control("field_fractal_branch_angle", "lfo_breathe", [29, 57]))
    if field in ({entry[1] for entry in FOLDED_VOLUME_DEMOS} | {"cross_sponge", "sierpinski_octahedron"}):
        controls.extend([control("field_volume_azimuth", "sway", [-42, 42]),
                         control("field_volume_elevation", "lfo_breathe", [12, 24])])
    node.update(settings)
    data["effect_graph"] = {"nodes": [{"id": "frame", "type": "source"}, node], "output": "field"}
    data["effect_graph_controls"] = controls
    return data


def choreographed_project(data, directory, *, swung=False, sections=False):
    """Pin one original click track and a matching, explicitly synthetic peak lane."""
    wave_path = directory / "choreography.wav"
    rate = 48000
    samples = array("h")
    for i in range(4 * rate):
        seconds = i / rate
        beat = int(2 * seconds)
        age = seconds - beat * .5
        value = 24000 * math.exp(-48 * age) * math.sin(2 * math.pi * (92 if beat % 2 == 0 else 184) * age)
        value *= min(1., age * 750)
        if sections and beat == 2:
            value = 26500 * math.exp(-19 * age) * math.sin(2 * math.pi * 64 * age) * min(1., age * 750)
        if swung and age >= 1/3:
            offbeat = age - 1/3
            value += 11500 * math.exp(-67 * offbeat) * math.sin(2 * math.pi * 284 * offbeat) * min(1., offbeat * 750)
        samples.append(round(value))
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(wave_path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(samples.tobytes())

    def ref(path):
        return dict(path=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    audio = ref(wave_path)
    data["audio"].update(source=audio, fade_seconds=0)
    data["clock"]["authority"] = "synthetic click score"
    if swung or sections:
        cue_path = directory / "score.lrc"
        cue_path.write_text("[00:01.00]score-drop\n", encoding="utf-8")
        data["cues"] = ref(cue_path)
    peak_path = directory / "choreography-peaks.json"
    write_recording(peak_path, Recording(
        "synthetic_bass_peaks", ("bass_peak",),
        tuple((1. if pip % 128 < 5 else -1.,) for pip in range(512)),
        RecordingClock(120, "synthetic click score", "confirmed", 0, "supplied", 0),
        json.dumps({"axes": [{"name": "bass_peak", "source_sha256": audio["sha256"]}]}),
    ))
    node = data["effect_graph"]["nodes"][-1]
    for row in node.get("field_choreography", {}).get("automaton", {}).get("inputs", []):
        motion = row.get("signal", {}).get("motion", {})
        if motion.get("kind") == "analysis":
            motion.update(file=ref(peak_path), source_sha256=audio["sha256"])
    # Existing presets keep their motion bindings. In this demo the deliberate
    # score owns orbit and generation; separate live properties remain drivable.
    data["effect_graph_controls"] = ([control("field_contrast", "lfo_breathe", [1.4, 3])]
                                      if node["field_type"] == "ca_reaction_diffusion_3d" else [])
    return wave_path, audio["sha256"]


def build(output, font, ffmpeg):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    font_face = ImageFont.truetype(str(font), 13)
    sections = []
    with TemporaryDirectory(prefix="procedural-imagery-", dir=output.parent) as scratch:
        scratch = Path(scratch)
        for slug, title, examples in (
            ("fractals", "Six new fractal families", FRACTALS),
            ("automata", "Cellular automata in 1D, 2D and 3D", AUTOMATA),
            ("fractal-constructions", "Fern, dragon, snowflake and Vicsek cross", NEW_FRACTALS),
            ("automata-dynamics", "Reversible rules, logic tracks and excitable media", NEW_AUTOMATA),
            ("branching-fractals", "Folded curves and recursive trees", BRANCHING_FRACTALS),
            ("propagating-automata", "Wider neighborhoods, species and motion", PROPAGATING_AUTOMATA),
            ("orbit-fractals", "Orbit densities and polygon lattices", ORBIT_FRACTALS),
            ("transport-automata", "Traffic, majority rules and regrowing fires", AUTOMATA_TRANSPORT),
            ("voxel-fractals", "Voxel fractals in projection and section", VOXEL_FRACTAL_DEMOS),
            ("reaction-automata", "Wide neighborhoods, refractory waves and reaction–diffusion", REACTION_DEMOS),
            ("folded-volumes", "Rotating voxel fractals and lit surfaces", FOLDED_VOLUME_DEMOS),
            ("rotating-lattices", "Reaction histories, reversible blocks and cyclic waves", ROTATING_LATTICE_DEMOS),
            ("gaskets-and-basins", "New gaskets and Halley root basins", GASKET_FRACTALS),
            ("authored-lattices", "Authored seeds and growing lattices", AUTHORED_LATTICES),
            ("beat-choreography", "Beat-locked choreography and timed inputs (with sound)", CHOREOGRAPHED),
            ("swung-cue-score", "Swung subdivisions, accents and cue restarts (with sound)", SWUNG_SCORE),
            ("section-changes", "Section changes: fade, cut and restore (with sound)", SECTION_SCORE),
            ("rule-choreography", "Automata rules change without a reset (with sound)", RULE_SCORE),
            ("orbit-traps", "Eight musical orbit traps for planar fractals (with sound)", ORBIT_TRAP_STUDIES),
            ("planar-maps", "Eight rational and memory-bearing fractal views (with sound)", PLANAR_MAP_STUDIES),
            ("voxel-sections", "Six new volumes and two automata section studies (with sound)", VOLUME_STUDIES),
            ("camera-flights", "Fractal flights and a reusable raster camera (with sound)", CAMERA_STUDIES),
            ("bitmap-flights", "Deep zoom: source detail vs magnified output", BITMAP_STUDIES),
            ("space-flights", "Space flight: parallax and redshift (synthetic fixture)", SPACE_STUDIES),
        ):
            frames = scratch / slug
            frames.mkdir()
            frame_count = 60 if slug == "camera-flights" else 45 if slug in {"bitmap-flights", "space-flights"} else FRAME_COUNT
            hashes = [set() for _ in examples]
            audio_path, audio_sha = None, None
            columns = {"automata": 4, "fractal-constructions": 2, "branching-fractals": 2, "orbit-fractals": 2,
                       "voxel-fractals": 2, "reaction-automata": 2, "folded-volumes": 2,
                       "orbit-traps": 4, "planar-maps": 4, "voxel-sections": 4, "bitmap-flights": 2, "space-flights": 1}.get(slug, 3)
            rows = (len(examples) + columns - 1) // columns
            with ExitStack() as stack:
                compositors = []
                for i, (_, field, settings) in enumerate(examples):
                    project = create_demo(frames / f"scene-{i}", str(font), width=WIDTH, height=HEIGHT)
                    data = config(Project.load(project), field, deepcopy(settings))
                    if slug in {"beat-choreography", "swung-cue-score", "section-changes", "rule-choreography",
                                "orbit-traps", "planar-maps", "voxel-sections", "camera-flights"}:
                        audio_path, audio_sha = choreographed_project(
                            data, project.parent, swung=slug == "swung-cue-score",
                            sections=slug in {"section-changes", "rule-choreography"})
                    if slug == "camera-flights":
                        install_camera_study(data, field, project.parent)
                    if slug == "bitmap-flights":
                        install_bitmap_study(data, field, project.parent, font)
                    if slug == "space-flights":
                        install_space_study(data, project.parent)
                    write_json(project, data)
                    compositor = Compositor(Project.load(project))
                    stack.callback(compositor.close)
                    compositors.append(compositor)
                for n in range(frame_count):
                    cell_height = HEIGHT + 24
                    sheet = Image.new("RGB", (columns * WIDTH, rows * cell_height), "#071124")
                    draw = ImageDraw.Draw(sheet)
                    for i, ((label, _, _), compositor) in enumerate(zip(examples, compositors)):
                        image = compositor.frame(n, apply_quality=False)[0].convert("RGB")
                        hashes[i].add(hashlib.sha256(image.tobytes()).hexdigest())
                        x, y = (i % columns) * WIDTH, (i // columns) * cell_height
                        sheet.paste(image, (x, y))
                        draw.text((x + 8, y + HEIGHT + 3), label, font=font_face, fill="#fff8db")
                    sheet.save(frames / f"frame-{n:03d}.png")
                    if n == (7 if slug in {"propagating-automata", "reaction-automata"}
                             else 43 if slug == "bitmap-flights" else 35 if slug == "camera-flights" else 18):
                        sheet.save(output / f"{slug}.png")
            if any(len(values) < 2 for values in hashes):
                raise RuntimeError(f"Static gallery examples: {[x[0] for x, h in zip(examples, hashes) if len(h) < 2]}")
            video = output / f"{slug}.mp4"
            subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                            "-framerate", str(FPS), "-i", str(frames / "frame-%03d.png"),
                            *(["-i", str(audio_path), "-c:a", "aac", "-shortest"] if audio_path else []),
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                            str(video)], check=True)
            subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-xerror",
                            "-i", str(video), "-f", "null", "-"], check=True)
            sections.append({
                "title": title, "video": video.name, "poster": f"{slug}.png",
                "sha256": hashlib.sha256(video.read_bytes()).hexdigest(), "fps": FPS, "frames": frame_count,
                **({"audio": {"kind": "synthetic click score", "source_sha256": audio_sha,
                              "bpm": 120, "first_beat_seconds": 0,
                              **({"swing": 1/3, "drop_beat": 2} if slug == "swung-cue-score" else {}),
                              **({"section_entry_beat": 2} if slug == "section-changes" else {}),
                              **({"rule_edit_beat": 2} if slug == "rule-choreography" else {})}}
                   if audio_sha else {}),
                "examples": [{"label": label, "field_type": field, "overrides": overrides,
                              "distinct_frames": len(hashes[i])}
                             for i, (label, field, overrides) in enumerate(examples)],
            })
    blocks = "\n".join(
        f'<section><h2>{escape(s["title"])}</h2>'
        f'<video controls playsinline preload="metadata" poster="{s["poster"]}" src="{s["video"]}"></video>'
        f'<p>{", ".join(escape(e["label"]) for e in s["examples"])}</p></section>' for s in sections)
    (output / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Procedural imagery | FrameRudiments</title>'
        '<style>body{margin:2rem auto;padding:0 1rem;max-width:68rem;background:#071124;'
        'color:#fff8db;font:1rem system-ui}a{color:#2ef1c4}video{width:100%;height:auto}</style>'
        '<a href="../">Visualisation Atlas</a><h1>Procedural imagery</h1>'
        '<p>Synthetic examples rendered by the compositor. Most are silent. Play the musical studies with '
        'sound for straight and swung timing, cue resets, section changes, timed rule changes, '
        'beat-locked orbit traps, smoothly swept 3D sections, and cameras on both fractals and raster output.</p>' + blocks +
        '<a href="evidence.json">Render evidence</a></html>\n', encoding="utf-8")
    write_json(output / "evidence.json", {"schema": "framerudiments.procedural-imagery-gallery.v1",
                                        "sections": sections})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--font", required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    build(args.output, args.font, args.ffmpeg)


if __name__ == "__main__":
    main()
