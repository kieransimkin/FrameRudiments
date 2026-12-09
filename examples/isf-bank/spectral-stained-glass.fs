/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Stained-glass cells with stereo spectrum illumination and warm gold seams.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Audio Visualizer","Generator"],
  "INPUTS":[
    {"NAME":"spectrum","TYPE":"audioFFT","MAX":256},
    {"NAME":"response","TYPE":"float","DEFAULT":1.0,"MIN":0.0,"MAX":1.0}
  ]
}*/
vec2 latticeJitter(vec2 cell) {
    vec2 phase = vec2(dot(cell, vec2(37.0, 91.0)), dot(cell, vec2(83.0, 47.0)));
    return .24 * sin(phase);
}
void main() {
    vec2 uv = isf_FragNormCoord;
    vec2 p = (uv - .5) * vec2(RENDERSIZE.x / RENDERSIZE.y, 1.) * 6.;
    vec2 tile = floor(p);
    vec2 inside = fract(p) - .5;
    vec2 selected = tile;
    vec2 facet = vec2(0.);
    float closest = 1e10;
    float runnerUp = 1e10;
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            vec2 offset = vec2(float(x), float(y));
            vec2 other = tile + offset;
            vec2 delta = inside - offset - latticeJitter(other);
            float d = dot(delta, delta);
            if (d < closest) {
                runnerUp = closest;
                closest = d;
                selected = other;
                facet = delta;
            } else if (d < runnerUp) {
                runnerUp = d;
            }
        }
    }
    float tint = .5 + .5 * sin(dot(selected, vec2(2.3, 1.9)));
    float bin = .002 + .16 * tint * tint * tint;
    float left = IMG_NORM_PIXEL(spectrum, vec2(bin, .25)).r;
    float right = IMG_NORM_PIXEL(spectrum, vec2(bin, .75)).r;
    float sound = response * min(1., 4. * mix(left, right, smoothstep(.15, .85, uv.x)));
    float caustic = .45 + .22 * sin(2.8 * facet.x - 5. * facet.y + 1.7 * TIME + tint * 4.);
    vec3 glass = mix(vec3(.04, .62, .65), vec3(.83, .12, .44), tint);
    glass = glass * (caustic + sound) + vec3(.19, .24, .15) * sound;
    float seam = 1. - smoothstep(.012, .075, runnerUp - closest);
    vec3 lead = vec3(.15, .085, .03) + vec3(.7, .43, .12) * (.16 + .32 * sound);
    gl_FragColor = vec4(mix(glass, lead, seam), 1.);
}
