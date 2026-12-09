/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Stereo Constellation: two classes of stars jitter to the channels on an indigo grid.",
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
    vec2 p = isf_FragNormCoord * vec2(27.0, 16.0);
    vec2 tile = floor(p);
    float hash = fract(sin(dot(tile, vec2(17.345, 53.123))) * 41617.133);
    float key = fract(hash + tile.x * 0.061);
    float l = IMG_NORM_PIXEL(wave, vec2(key, 0.25)).r - 0.5;
    float r = IMG_NORM_PIXEL(wave, vec2(key, 0.75)).r - 0.5;
    float flicker = IMG_NORM_PIXEL(spectrum, vec2(0.003 + key * key * 0.23, 0.25)).r;
    vec2 centre = vec2(0.5) + 0.51 * vec2(l, r);
    vec2 d = abs(fract(p) - centre);
    float core = exp(-33.0 * length(d));
    float spike = exp(-8.0 * (d.x + d.y)) * exp(-45.0 * min(d.x, d.y));
    float halo = max(0.0, 0.31 + 0.14 * sin(TIME * 1.6 + hash * 15.0) + flicker * 0.81);
    vec3 tint = mix(vec3(0.25, 0.42, 0.98), vec3(0.98, 0.62, 0.23), step(0.79, hash));
    vec3 colour = vec3(0.013, 0.015, 0.057) + (core + 0.23 * spike) * halo * tint;
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
