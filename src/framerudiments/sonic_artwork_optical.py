"""Optical and geometric looks for the cue-timed artwork renderer."""
from math import cos, sin, tau


def _twist_loop(np, u, v, rgb, read, f):
    r = np.hypot(u,v)
    theta = np.arctan2(v,u)
    radius = .30+.060*f.low+.026*cos(f.turn)
    twist = np.cos(theta*(1+round(f.density)) - f.turn)
    width = (.042+.060*f.mid)*(.12+.88*np.abs(twist))
    z = (r-radius)/width
    inside = np.clip(.5+(1-np.abs(z))*width/f.pixel,0,1)[...,None]
    # Mirroring the back keeps the artwork continuous through a narrow fold.
    face = read(np.cos(theta+f.turn+f.speed*sin(f.turn))*f.x_extent*.89,
                np.clip(z,-1,1)*f.y_extent*.69*np.sign(twist))
    shadow, warm, cool, shine = f.palette
    front = np.where((twist >= 0)[...,None],cool,warm)
    material = face+(front-face)*(.24+.24*(1-np.abs(twist))[...,None])
    edge = np.exp(-np.square((np.abs(z)-.89)/.18))
    material += (shine-material)*edge[...,None]*(.13+.56*f.high)
    ground = rgb*.39+shadow*.25
    return ground+(material-ground)*inside


def _perspective_carpet(np, u, v, rgb, read, f):
    horizon = -.10+.054*sin(f.turn)
    z = np.maximum(v-horizon,.044)
    # There is no depth singularity at the horizon; far rows disappear into
    # haze before the sampling denominator reaches its minimum.
    tiles = (2.0+2.7*f.density)
    a = u*tiles*(.30+.18*f.low)/z
    b = (.29+.15*f.speed)/z + f.turn/tau
    x, y = a%1-.5, b%1-.5
    donor = read(2*x*f.x_extent,2*y*f.y_extent)
    shadow, fog, tile, light = f.palette
    distance = np.clip(1-z/(.31+.30*f.mid),0,1)
    plane = donor+(fog-donor)*(.12+.63*distance[...,None])
    grout = np.minimum(.5-np.abs(x),.5-np.abs(y))
    grid = np.exp(-np.square(grout/(.018+.046*f.mid)))
    glint = (.5+.5*np.cos(tau*y))**8 * (.11+.46*f.high)
    plane += (tile-plane)*(.23*grid[...,None])
    plane += (light-plane)*(glint*(1-distance))[...,None]
    clear = np.clip((v-horizon)*12,0,1)[...,None]
    sky = rgb*.55+shadow*.30
    return sky+(plane-sky)*clear


def _folded_corners(np, u, v, rgb, read, f):
    x,y = u/f.x_extent,v/f.y_extent
    # Corner creases have separate phase offsets, but all use the same pulse.
    ad = np.where(x>=0,1.45,0.)+np.where(y>=0,2.3,0.)
    lift = (.5+.5*np.cos(f.turn+ad))
    crease = 1.73 - lift*(.37+.31*f.low+.22*f.speed)
    dist = np.abs(x)+np.abs(y)-crease
    turn = np.maximum(dist,0)
    flap_x = (x-turn*np.sign(x))*f.x_extent
    flap_y = (y-turn*np.sign(y))*f.y_extent
    back = read(flap_x,flap_y)
    ink, paper, shade, light = f.palette
    tooth = .5+.5*np.sin(tau*(x*(7+28*f.density)+y*18))
    back = back+(paper-back)*(.52+.16*tooth[...,None])
    choose = np.clip(.5+dist*(38-15*f.mid),0,1)[...,None]
    darken = np.exp(-np.square((dist+.018)/(.018+.05*f.mid)))*(1-choose[...,0])
    floor = rgb+(ink-rgb)*(.49*darken)[...,None]
    floor += (shade-floor)*(.09*lift*(1-choose[...,0]))[...,None]
    material = floor+(back-floor)*choose
    edge = np.exp(-np.square(dist/.016))*(.15+.54*f.high)
    return material+(light-material)*edge[...,None]


def _prism_petals(np, u, v, rgb, read, f):
    rho = np.hypot(u,v)
    theta = np.arctan2(v,u)
    petals = 4+round(5*f.density)
    # Integral petal count gives identical values across the atan2 seam.
    petal = np.cos(petals*theta-f.turn)
    outer = (.23+.16*f.low)*(1+.26*petal)+.040*cos(f.turn)
    edge = rho-outer
    bent = theta+.47*f.speed*np.sin(petals*theta-f.turn+rho*9)
    radius = rho*(.67+.35*petal)
    donor = read(radius*np.cos(bent),radius*np.sin(bent))
    ink, warm, cool, light = f.palette
    tint = warm+(cool-warm)*(.5+.5*petal)[...,None]
    ring = np.clip(.5-edge/(2*f.pixel+.021*f.mid),0,1)[...,None]
    focal = np.clip(rho/.045,0,1)[...,None]
    colour = donor+(tint-donor)*(.22+.16*petal[...,None])
    base = rgb*.57+ink*.28
    material = base+(colour-base)*ring*focal
    rim = np.exp(-np.square(edge/(2*f.pixel+.013*f.mid)))
    return material+(light-material)*((.13+.51*f.high)*rim)[...,None]


def _tilted_planes(np, u, v, rgb, read, f):
    ink,warm,cool,light = f.palette
    result = rgb*.36+ink*.38
    for side, tint in ((-1,warm),(1,cool)):
        pivot = side*f.x_extent*(.41+.10*cos(f.turn))
        swing = np.clip((.61+.33*np.cos(f.turn+side*.9)),.25,.94)
        width = f.x_extent*(.51+.20*f.low)*swing
        x = (u-pivot)/width
        # Project an upright rectangle with an uneven near and far edge.
        taper = .83+side*np.clip(x,-1,1)*(.11+.20*f.speed)
        y = (v-side*.043*sin(f.turn))/(f.y_extent*taper)
        donor = read(x*f.x_extent, y*f.y_extent)
        coverage = np.clip((1-np.maximum(np.abs(x),np.abs(y)))*(33+34*f.mid)+.5,0,1)[...,None]
        gradient = .5+.5*np.sin((.9+3.3*f.density)*x+f.turn+side)
        finish = donor+(tint-donor)*(.16+.15*gradient[...,None])
        finish += (light-finish)*(.07+.40*f.high)*gradient[...,None]**7
        result += (finish-result)*coverage
    return result


def _pixel_embers(np, u, v, rgb, read, f):
    pitch = max(5*f.pixel, 1/(21+34*f.density))
    i,j = np.floor(u/pitch+.5),np.floor(v/pitch+.5)
    x,y = u/pitch-i,v/pitch-j
    phase = f.turn + i*1.84 + j*2.68
    jump = .11*np.sin(phase)*(1+.87*f.speed)
    lift = (.14+.21*f.low)*np.cos(phase)
    radius = .18+.11*f.mid
    flash = (.5+.5*np.cos(phase+.45))**3
    r = np.hypot(x-jump,y-lift)
    sparks = np.clip((radius-r)*pitch/f.pixel+.5,0,1)
    donor = read(i*pitch,j*pitch)
    # A dim copy preserves the shape between moving, source-coloured pixels.
    shadow,warm,cool,light = f.palette
    result = .35*rgb+.37*shadow
    chroma = warm+(cool-warm)*flash[...,None]
    soft = .065+.16*flash
    material = donor+(chroma-donor)*.26
    material += (light-material)*(.13+.48*f.high)*flash[...,None]
    result += (material-result)*np.clip(sparks+soft*np.exp(-r*4),0,1)[...,None]
    return result


def _cellular_reveal(np, u, v, rgb, read, f):
    pitch = max(8*f.pixel,1/(7+16*f.density))
    row = np.floor(v/pitch+.5)
    stagger = row%2*.5
    col = np.floor(u/pitch-stagger+.5)
    x,y = u/pitch-col-stagger,v/pitch-row
    active = (.5+.5*np.sin(f.turn+.66*col-1.06*row))**(.70+f.speed)
    radius = .14+(.30+.25*f.low)*active
    r = np.hypot(x,y)
    soft = f.pixel/pitch+.10*f.mid
    hole = np.clip(.5+(radius-r)/soft,0,1)[...,None]
    donor = read(u-x*pitch*.34*active,v-y*pitch*.34*active)
    ink,warm,cool,light = f.palette
    portal = donor+(warm+(cool-warm)*active[...,None]-donor)*.22
    frame = rgb*.53+ink*.32
    result = frame+(portal-frame)*hole
    rim = np.exp(-np.square((r-radius)/soft))
    return result+(light-result)*((.09+.48*f.high)*rim)[...,None]


def _chromatic_bleed(np, u, v, rgb, read, f):
    def luma(value):
        return (value[...,0]*.2126+value[...,1]*.7152+value[...,2]*.0722)/255

    cross = np.sin(tau*v*(1.1+2.9*f.density)-f.turn)
    distance = .021+.085*f.low+.066*f.speed
    first = read(u-distance*(.55+.45*cos(f.turn)),v+.032*cross)
    other = read(u+distance*(.64+.36*sin(f.turn)),v-.032*cross)
    tone = luma(rgb)
    # Only brightness transitions deposit pigment: a uniform field does not
    # acquire a coloured offset even when the look's amount is fully open.
    a = np.clip((luma(first)-tone)*(1.80+1.35*f.mid),0,1)
    b = np.clip((luma(other)-tone)*(1.80+1.35*f.mid),0,1)
    _, warm, cool, light = f.palette
    treated = rgb+(warm-rgb)*(.81*a[...,None])
    treated += (cool-treated)*(.81*b[...,None])
    sheen = np.minimum(a,b)*(.13+.58*f.high)+.24*f.high*np.maximum(a,b)
    return treated+(light-treated)*sheen[...,None]


OPTICAL_VIEWS = {
    "twist-loop": _twist_loop,
    "perspective-carpet": _perspective_carpet,
    "folded-corners": _folded_corners,
    "prism-petals": _prism_petals,
    "tilted-planes": _tilted_planes,
    "pixel-embers": _pixel_embers,
    "cellular-reveal": _cellular_reveal,
    "chromatic-bleed": _chromatic_bleed,
}
