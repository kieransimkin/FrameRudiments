/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Signal Prism: a source-clocked two-channel light sculpture.",
  "CREDIT": "FrameRudiments contributors",
  "CATEGORIES": ["Audio Visualizer", "Generator"],
  "INPUTS": [
    {"NAME": "wave", "TYPE": "audio", "MAX": 512},
    {"NAME": "spectrum", "TYPE": "audioFFT", "MAX": 256},
    {"NAME": "response", "TYPE": "float", "MIN": 0.0, "MAX": 1.0, "DEFAULT": 1.0}
  ]
}*/
void main() {
    vec2 p = (isf_FragNormCoord - vec2(0.5)) * vec2(RENDERSIZE.x / RENDERSIZE.y, 1.0);
    float r = length(p);
    float a = atan(p.y, p.x + 0.00001);
    float u = 0.5 + 0.5 * cos(a);
    float v = 0.5 + 0.5 * sin(a + 0.22);
    float wa = IMG_NORM_PIXEL(wave, vec2(u, 0.25)).r - 0.5;
    float wb = IMG_NORM_PIXEL(wave, vec2(v, 0.75)).r - 0.5;
    float band = IMG_NORM_PIXEL(spectrum, vec2(0.004 + 0.16 * pow(u, 2.7), 0.25)).r;
    float hair = IMG_NORM_PIXEL(spectrum, vec2(0.012 + 0.26 * pow(v, 2.2), 0.75)).r;
    float base = 0.23 + 0.016 * sin(a * 5.0 + TIME * 0.55);
    float front = base + response * (wa * 0.25 + band * 0.15);
    float back = base + 0.051 + response * (wb * 0.17 + hair * 0.13);
    float ink = 1.0 - smoothstep(0.002, 0.018, abs(r - front));
    float silk = 1.0 - smoothstep(0.002, 0.012, abs(r - back));
    float veins = 0.09 * pow(abs(sin(a * 18.0 + TIME * 0.5)), 7.0) * exp(-10.0 * abs(r - base));
    float halo = exp(-14.0 * abs(r - front));
    vec3 shade = vec3(0.027, 0.045, 0.105) + 0.16 * halo * vec3(0.17, 0.41, 0.84);
    shade = shade + ink * vec3(0.21, 0.84, 0.93) + silk * vec3(0.63, 0.26, 0.91);
    shade = shade + veins * vec3(0.28, 0.73, 0.94);
    gl_FragColor = vec4(clamp(shade, 0.0, 1.0), 1.0);
}
