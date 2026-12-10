"""Source-clock optical, print and motion looks for cue-timed artwork."""

from dataclasses import dataclass
from math import cos, sin, tau

from PIL import Image

from .sonic_artwork_optical import OPTICAL_VIEWS


@dataclass(frozen=True)
class _Look:
    pixel: float
    x_extent: float
    y_extent: float
    turn: float
    low: float
    mid: float
    high: float
    density: float
    speed: float
    palette: tuple


def _luma(rgb):
    return (rgb[..., 0]*.2126 + rgb[..., 1]*.7152 + rgb[..., 2]*.0722)/255


def _interference_pool(np, u, v, rgb, read, look):
    spread = .18 + .08*cos(look.turn)
    ra = np.hypot(u+spread, v-.07*sin(look.turn))
    rb = np.hypot(u-spread, v+.07*sin(look.turn))
    cycles = 5 + 18*look.density
    a = tau*cycles*ra-look.turn
    b = tau*cycles*rb+look.turn
    wave = .5*(np.sin(a)+np.sin(b))
    refraction = .018+.047*look.low+.024*look.speed
    sx = u+refraction*(np.cos(a)-np.cos(b))*.5
    sy = v-refraction*wave*(.5+.55*look.mid)
    donor = read(sx, sy)
    crest = np.clip((wave-.50+.29*look.mid)*2, 0, 1)**2
    valley = np.clip(-wave, 0, 1)[..., None]
    shaded = donor+(look.palette[0]-donor)*(.26*valley)
    return shaded+(look.palette[3]-shaded)*((.16+.60*look.high)*crest)[..., None]


def _banner_wave(np, u, v, rgb, read, look):
    along = np.clip((u+look.x_extent)/(2*look.x_extent), 0, 1)
    theta = tau*along*(1.03+2.1*look.density)-look.turn
    flex = along**1.5*(.045+.120*look.low+.090*look.speed)
    height = np.sin(theta)*flex
    center = v-height
    width = .78*look.y_extent*(1-.19*along)
    visible = np.clip(.5+(width-np.abs(center))/look.pixel, 0, 1)
    donor = read(u-.42*height, center*look.y_extent / width)
    backs = rgb*.44+look.palette[0]*.25
    shaded = donor*(.79+.21*np.cos(theta))[..., None]
    sheen = (.5+.5*np.cos(theta+.65))**(8-4*look.mid)
    border = np.exp(-np.square((np.abs(center)-width)/(3*look.pixel)))
    lit = shaded+(look.palette[3]-shaded)*(
        (.10+.42*look.high)*sheen[..., None]+(.13*border)[..., None])
    return backs+(lit-backs)*visible[..., None]


def _split_exposure(np, u, v, rgb, read, look):
    line = .30*look.x_extent*sin(look.turn)
    line += (.025+.092*look.density)*np.sin(tau*v*(1.2+look.speed)+look.turn)
    offset = (.03+.06*look.low)*np.sin(look.turn+tau*v*1.4)
    cold = read(u-offset, v)
    warm = read(u+offset, v)
    negative = 1 - _luma(cold)
    shadow, amber, blue, white = look.palette
    cool_grade = shadow + (blue-shadow)*negative[..., None]
    hot_grade = amber + (white-amber)*_luma(warm)[..., None]
    half_feather = 2*look.pixel+.025*look.mid
    mask = np.clip(.5+(u-line)/(2*half_feather),0,1)[...,None]
    a = .20*cold+.80*cool_grade
    b = .55*warm+.45*hot_grade
    result = a+(b-a)*mask
    seam = np.exp(-np.square((u-line)/(2*half_feather)))
    return result+(white-result)*((.05+.38*look.high)*seam)[...,None]


def _radar_sweep(np, u, v, rgb, read, look):
    radius = np.hypot(u,v)
    theta = np.arctan2(v,u)
    # A single trailing fan opens smoothly at both ends and wraps without
    # using saved frames. The radial wave remains on the source clock.
    bearing = (theta-look.turn+.7) % tau
    width = .88+.49*look.speed+.72*look.low
    # sin(pi) in a float32 stripe can be slightly negative. Clamp
    # before the fractional exponent and keep pixels outside the fan dark.
    fan = np.maximum(0, np.sin(np.pi*np.clip(bearing/width, 0, 1)))
    angular = fan**(2.9-1.05*look.mid)
    angular *= np.clip(radius/.043,0,1)
    grid = radius*(8+22*look.density)-look.turn/tau
    rings = np.exp(-np.square((grid-np.floor(grid+.5))*(11-3.0*look.mid)))
    shadow, phos, tint, hot = look.palette
    dark = rgb*.36 + shadow*.31
    colour = phos+(tint-phos)*_luma(rgb)[...,None]
    lit = .64*rgb+.36*colour
    view = dark+(lit-dark)*angular[..., None]
    ink = (rings*(.065+angular*(.24+.49*look.high)))[...,None]
    return view+(hot-view)*ink


def _slit_stretch(np, u, v, rgb, read, look):
    slit = look.x_extent*(.58*sin(look.turn)+.16*cos(look.turn))
    delta = u-slit
    width = .036+.071*look.low+.029*look.density
    dist = np.abs(delta)
    # Outside the scanning band stretch a narrow slice of this image.
    # No time-offset samples are involved.
    factor = np.exp(-dist*(3.0+look.speed*9))
    captured = read(slit+delta*(.040+.96*factor), v+.032*np.sin(u*12+look.turn)*look.mid)
    steel, seam, veil, flash = look.palette
    slats = .5+.5*np.cos(tau*v*(8+26*look.density)+look.turn)
    smear = captured+(veil-captured)*(.18+.22*slats[...,None])
    focus = np.exp(-np.square(delta/width))[..., None]
    result = smear+(rgb-smear)*focus
    result += (steel-result)*(.12*(1-factor[...,None]))
    edge = np.exp(-np.square((dist-width)/(2.8*look.pixel+.009*look.mid)))
    glow = ((.08+.53*look.high)*edge)[...,None]
    return result+(seam*.34+flash*.66-result)*glow


def _lens_array(np, u, v, rgb, read, look):
    pitch = max(5*look.pixel, 1/(8+14*look.density))
    i = np.floor(u/pitch+.5)
    j = np.floor(v/pitch+.5)
    x = u/pitch-i
    y = v/pitch-j
    r = np.hypot(x,y)
    flash = .5+.5*np.cos(look.turn+.60*i-.37*j)
    bend = (.46+.61*look.low+.26*look.speed)*(1-np.clip(r*1.55,0,1))*flash
    donor = read(u-x*pitch*bend,v-y*pitch*bend)
    frame = np.exp(-np.square((.5-np.maximum(np.abs(x),np.abs(y)))*pitch /
                              ((.9+1.5*look.mid)*look.pixel)))
    point = np.exp(-np.square((x+.16)/.19)-np.square((y+.16)/.15))
    gloss = (.14+.50*look.high)*point*flash
    tinted = donor+(look.palette[2]-donor)*(.12*flash[..., None])
    tinted += (look.palette[0]-tinted)*(.48*frame[..., None])
    return tinted+(look.palette[3]-tinted)*gloss[...,None]


def _ember_wash(np, u, v, rgb, read, look):
    frontier = look.x_extent*.78*sin(look.turn)
    wave = np.sin(tau*v*(1.2+4*look.density)+look.turn)
    d = u-frontier-(.044+.12*look.speed)*wave
    bite = np.clip(.5-d*(7+7*look.mid), 0, 1)
    soot, glow, ember, spark = look.palette
    burnt = rgb*.48+soot*.26
    roll = rgb+(burnt-rgb)*bite[...,None]
    hot_band = np.exp(-np.square(d/(.024+.072*look.low)))
    shimmer = read(u+.014*hot_band*np.sin(85*v+look.turn),
                   v+.015*hot_band*np.sin(65*u-look.turn))
    juice = np.clip((.23+.77*_luma(shimmer))*hot_band,0,1)
    roll += (glow-roll)*(.78*juice[...,None])
    core = hot_band**4
    sparks = core*(.23+.77*(.5+.5*np.sin(tau*v*(11+look.density*18)-look.turn))**8)
    roll += (ember-roll)*(.40*core[...,None])
    return roll+(spark-roll)*((.11+.63*look.high)*sparks)[...,None]


def _silhouette_cast(np,u,v,rgb,read,look):
    offset = .026+.127*look.low+.064*look.speed
    x, y = offset*cos(look.turn),offset*sin(look.turn)
    near = np.clip((_luma(read(u-x,v-y))-.18)/(.31+.34*look.mid),0,1)
    far = np.clip((_luma(read(u-1.5*x,v-1.5*y))-.18)/(.40+.34*look.mid),0,1)
    shadow, tinted, screen, hot = look.palette
    wash = .5+.5*np.cos(tau*(u*(.55+1.1*look.density)+v*.36)-look.turn)
    background = tinted+(screen-tinted)*(.30+.56*wash[...,None])
    silhouette = np.clip(near*.80+far*.38,0,1)
    body = background+(shadow-background)*silhouette[...,None]
    edge = np.clip((_luma(rgb)-.48)*1.9,0,1)*(.27+.62*look.high)
    body += (hot-body)*edge[...,None]
    return .78*body+.22*rgb


VIEWS = {
    "interference-pool": _interference_pool,
    "banner-wave": _banner_wave,
    "split-exposure": _split_exposure,
    "radar-sweep": _radar_sweep,
    "slit-stretch": _slit_stretch,
    "lens-array": _lens_array,
    "ember-wash": _ember_wash,
    "silhouette-cast": _silhouette_cast,
    **OPTICAL_VIEWS,
}
STUDIO_MODES = tuple(VIEWS)


def render_studio(mode, plate, palette, seed, bands, controls, depth, pulse, sample):
    """Apply one studio look to a current RGBA plate, never to saved frames."""
    import numpy as np

    w,h = plate.size
    unit = min(w,h)
    cx,cy = (w-1)/2,(h-1)/2
    angle = tau*controls["phase"]
    ca,sa = cos(angle),sin(angle)
    x = (np.arange(w,dtype=np.float32)[None,:]-cx)/unit
    turn = tau*((pulse+(seed%313)/313) % 1)
    extent_x = max(1/unit, (abs(ca)*w+abs(sa)*h)/(2*unit))
    extent_y = max(1/unit, (abs(sa)*w+abs(ca)*h)/(2*unit))
    colours = tuple(np.asarray(palette[j%len(palette)][:3],dtype=np.float32) for j in range(4))
    look = _Look(1/unit,extent_x,extent_y,turn,*bands,controls["density"],controls["speed"],colours)
    source = np.asarray(plate.convert("RGBa")) if mode != "radar-sweep" else None
    out = np.array(plate)
    effect = VIEWS[mode]
    for top in range(0,h,64):
        end = min(top+64,h)
        y = (np.arange(top,end,dtype=np.float32)[:,None]-cy)/unit
        u,v = ca*x+sa*y,-sa*x+ca*y
        rgb = out[top:end,:,:3]

        def read(sx,sy):
            tap = sample(source,cx+unit*(ca*sx-sa*sy),cy+unit*(sa*sx+ca*sy))
            return tap[...,:3]+rgb*(1-tap[...,3:4]/255)

        treated = effect(np,u,v,rgb,read,look)
        rgb[:] = np.rint(np.clip(rgb+depth*(treated-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(out)
