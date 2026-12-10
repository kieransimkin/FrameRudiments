"""Extra source-clock looks for the cue-timed artwork renderer.

Treatments work on independent stripes of the current plate, with the same
premultiplied sampler as the other artwork looks. No frame history is needed.
"""
from math import cos, sin, tau

from PIL import Image

ENCORE_MODES = ("hex-portal", "ribbon-slalom", "thermal-wake", "contact-sheet-pulse", "moire-screen", "diamond-split")


def _hex_portal(u, v, turn, bands, controls, depth):
    import numpy as np

    x = u-.065*cos(turn)
    y = v-.052*sin(turn)
    d = np.maximum(np.abs(x), np.maximum(np.abs(.5*x+.866*y), np.abs(.5*x-.866*y)))
    radius = .22+.17*bands[0]+.087*cos(turn)*depth
    twist = (.28+.84*controls["speed"])*np.sin(turn+d*4.6)
    stretch = .82+.46*controls["density"]+.32*bands[1]
    sx = (x*np.cos(twist)-y*np.sin(twist))*stretch
    sy = (x*np.sin(twist)+y*np.cos(twist))*stretch
    inner = np.clip((radius-d)*125+.5, 0, 1)
    rim = np.exp(-np.square((d-radius)/(.005+.013*bands[1])))
    secondary = np.exp(-np.square((d-radius-.032)/.005))
    swing = .42+.58*(.5+.5*np.sin(tau*(x*1.8-y*.52)+turn))
    light = (.28+.55*bands[2])*swing*rim + .18*secondary
    return sx, sy, inner, light


def _ribbon_slalom(u, v, turn, bands, controls):
    import numpy as np

    n = 2.5+6*controls["density"]
    bend = np.sin(tau*v*(1.4+controls["speed"])+turn)
    cross = tau*(u*n + .34*bend)+turn
    swing = (.020+.064*bands[0]+.043*controls["speed"])*np.sin(cross)
    lift = (.017+.036*bands[1])*np.sin(cross+.65)*bend
    crest = (.5+.5*np.cos(cross+.45))**7
    return u+swing, v+lift, crest*(.085+.47*bands[2])


def _diamond_split(u, v, turn, bands, controls, depth):
    import numpy as np

    # Four mirrored quadrants in a tilted grid. An oscillating offset
    # changes which part of the current image shows in each half.
    radius = np.maximum(np.abs(u)+np.abs(v), 1e-6)
    stride = .74+.36*controls["density"]
    x = np.abs(u)*stride + .045*sin(turn)
    y = np.abs(v)*stride + .056*cos(turn)
    sk = (.50+.38*controls["speed"]+.31*bands[0])
    stretch = 1+depth*bands[1]*.65
    sx = (x-y)*sk*stretch
    sy = (x+y)*.84-.27
    seam = np.exp(-np.square(np.minimum(np.abs(u),np.abs(v))/.007))
    bound = np.exp(-np.square((radius-(.46+.09*cos(turn)))/(.006+.011*bands[1])))
    return sx, sy, (seam*.6+bound*.4)*(.32+.62*bands[2])


def _moire_screen(u, v, rgb, turn, bands, controls, palette):
    import numpy as np

    frequency = 19+48*controls["density"]
    skew = .070+.085*sin(turn)+controls["speed"]*.085
    a = .5+.5*np.cos(tau*(u+.36*v)*frequency)
    b = .5+.5*np.cos(tau*(u+(.36+skew)*v)*frequency + turn)
    fringe = (a*b)**(.48+.7*bands[1])
    beats = .5+.5*np.cos(tau*v*(1.6+3*bands[0])+turn)
    ink, alternate, glow, paper = palette
    substrate = .64*rgb+.36*paper
    dye = ink+(alternate-ink)*beats[..., None]
    printed = substrate+(dye-substrate)*(.13+.56*fringe[..., None])
    sparkle = (.5+.5*np.cos(tau*(1.3*u-v)-turn))**2
    return printed+(glow-printed)*((.09+.26*bands[2])*fringe*sparkle)[..., None]


def _thermal_colours(donor, rgb, u, v, turn, bands, controls, palette):
    import numpy as np

    luma = (donor[...,0]*.2126+donor[...,1]*.7152+donor[...,2]*.0722)/255
    key = .5+.5*np.sin(tau*(v*(2.1+3*controls["density"])+.25*u) - turn)
    heat = np.clip(luma*(1.45+.54*bands[0])+key*(.11+.18*bands[1]), 0, 1)
    ink, ember, flame, flare = palette
    curve = heat[..., None]
    lifted = ink+(ember-ink)*np.clip(curve*2.1, 0, 1)
    lifted += (flame-lifted)*np.clip((curve-.27)*2.08, 0, 1)
    lifted += (flare-lifted)*np.clip((curve-.64)*(2.7+bands[2]), 0, 1)
    line = np.exp(-np.square(np.sin(tau*heat*3.5)*7))
    lifted += (flare-lifted)*(.08+.45*bands[2])*line[..., None]*curve
    return .78*lifted+.22*rgb


def render_encore(mode, plate, palette, seed, bands, controls, depth, pulse, sample):
    """Return a treatment of the current RGBA plate, retaining its alpha."""
    import numpy as np

    w, h = plate.size
    unit = min(w,h)
    cx, cy = (w-1)/2, (h-1)/2
    px = np.arange(w,dtype=np.float32)[None,:]
    x = (px-cx)/unit
    turn = tau*((pulse+(seed%313)/313) % 1)
    theta = tau*controls["phase"]
    ca, sa = cos(theta), sin(theta)
    out = np.array(plate)
    source = np.asarray(plate.convert("RGBa")) if mode != "moire-screen" else None
    colours = np.asarray([palette[j%len(palette)][:3] for j in range(4)],dtype=np.float32)
    for top in range(0, h, 64):
        end = min(top+64,h)
        py = np.arange(top,end,dtype=np.float32)[:,None]
        y = (py-cy)/unit
        u, v = ca*x+sa*y, -sa*x+ca*y
        rgb = out[top:end,:,:3]
        if mode == "moire-screen":
            treated = _moire_screen(u, v, rgb, turn, bands, controls, colours)
        else:
            margin = None
            if mode == "hex-portal":
                sx, sy, portal, edge = _hex_portal(u,v,turn,bands,controls,depth)
            elif mode == "ribbon-slalom":
                sx, sy, edge = _ribbon_slalom(u,v,turn,bands,controls)
            elif mode == "diamond-split":
                sx, sy, edge = _diamond_split(u,v,turn,bands,controls,depth)
            elif mode == "thermal-wake":
                drift = np.sin(tau*u*2.1+turn)*(.024+.070*controls["speed"]+.040*bands[0])
                sx = u+.48*drift
                sy = v-drift-np.cos(turn)*.051
            else:  # Four same-frame exposures in a moving contact sheet.
                gx = (px+.5)*2/w
                gy = (py+.5)*2/h
                row, col = np.floor(gy), np.floor(gx)
                xx, yy = gx-col-.5, gy-row-.5
                frame = row*2+col
                beat = .5+.5*np.cos(turn+frame*tau/4+theta)
                inset = .039 + .044*controls["density"]+.047*bands[1]
                margin = np.clip((.5-inset-np.maximum(np.abs(xx),np.abs(yy)))*min(w,h)*.55+.5,0,1)
                zoom = .95-(.13+.17*controls["speed"]+.16*bands[0])*beat
                dx = xx*w*zoom+cx+beat*unit*(col-.5)*.090
                dy = yy*h*zoom+cy+beat*unit*(row-.5)*.090
            if mode != "contact-sheet-pulse":
                dx,dy = cx+unit*(ca*sx-sa*sy),cy+unit*(sa*sx+ca*sy)
            tap = sample(source,dx,dy)
            opacity = tap[...,3:4]/255
            donor = tap[...,:3]+rgb*(1-opacity)
            if mode == "hex-portal":
                under = rgb*.47+colours[0]*.30
                treated = under+(donor-under)*portal[...,None]
                treated += (colours[3]-treated)*np.clip(edge,0,1)[...,None]
            elif mode == "thermal-wake":
                treated = _thermal_colours(donor,rgb,u,v,turn,bands,controls,colours)
            elif mode == "contact-sheet-pulse":
                # The active panel catches a light independently of the
                # four geometrically identical frames of the live image.
                matte = .69*colours[0]+.26*rgb
                frame_colour = donor+(colours[1]-donor)*(.17+.17*beat[...,None])*opacity
                frame_colour += (colours[3]-frame_colour)*(.16+.40*bands[2])*beat[...,None]*opacity
                treated = matte+(frame_colour-matte)*margin[...,None]
            else:
                tint = colours[1] if mode == "diamond-split" else colours[2]
                material = donor+(tint-donor)*(.13*opacity)
                treated = material+(colours[3]-material)*edge[...,None]
        rgb[:] = np.rint(np.clip(rgb+depth*(treated-rgb),0,255)).astype(np.uint8)
    return Image.fromarray(out)
