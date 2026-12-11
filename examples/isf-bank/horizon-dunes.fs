/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Horizon Dunes: a perspective wireframe landscape with separate stereo terrain elevations.",
  "CREDIT": "FrameRudiments contributors",
  "CATEGORIES": [
    "Audio Visualizer",
    "Generator"
  ],
  "INPUTS": [
    {
      "NAME": "wave",
      "TYPE": "audio",
      "MAX": 512
    },
    {
      "NAME": "spectrum",
      "TYPE": "audioFFT",
      "MAX": 256
    }
  ]
}*/
void main() {
    vec2 p = isf_FragNormCoord;
    float d = max(0.08, 0.08 + p.y);
    float u = 0.5 + 0.5 * sin((p.x - 0.5) * 2.2 / d);
    float l = IMG_NORM_PIXEL(wave, vec2(u, 0.25)).r - 0.5;
    float r = IMG_NORM_PIXEL(wave, vec2(u, 0.75)).r - 0.5;
    float amplitude = mix(l, r, smoothstep(0.34, 0.66, p.x));
    float bin = 0.008 + 0.22 * u * u;
    float energy = IMG_NORM_PIXEL(spectrum, vec2(bin, 0.25)).r;
    float distanceLine = abs(fract((1.9 / d) + TIME * 0.48 + amplitude * 1.8) - 0.5);
    float crossLine = abs(fract((p.x - 0.5) * 8.5 / d + amplitude * 0.4) - 0.5);
    float stripes = smoothstep(0.445, 0.496, max(distanceLine, crossLine));
    float horizon = 1.0 - smoothstep(0.39, 0.53, p.y + 0.18 * amplitude + 0.32 * energy);
    float sun = 1.0 - smoothstep(0.095, 0.104, length((p - vec2(0.5, 0.58)) * vec2(1.6, 1.0)));
    vec3 sky = mix(vec3(0.035, 0.018, 0.11), vec3(0.19, 0.055, 0.16), exp(-3.5 * abs(p.y - 0.52)));
    vec3 colour = sky + (1.0 - horizon) * sun * vec3(0.83, 0.34, 0.14);
    colour = colour + horizon * stripes * vec3(0.26, 0.28, 0.8);
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
