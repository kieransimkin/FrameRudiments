/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Prism Mosaic: angular stained-glass panes tint from the two spectra independently.",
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
    vec2 mosaic = p * vec2(11.0, 8.0);
    vec2 index = floor(mosaic);
    vec2 facet = fract(mosaic);
    float h = fract(sin(dot(index, vec2(41.23, 79.91))) * 43758.54);
    float lane = step(facet.x, facet.y);
    float u = 0.004 + 0.19 * h * h;
    float amp = IMG_NORM_PIXEL(spectrum, vec2(u, mix(0.25, 0.75, lane))).r;
    float wavelet = IMG_NORM_PIXEL(wave, vec2(h, 0.25)).r - 0.5;
    float border = min(min(facet.x, 1.0 - facet.x), min(facet.y, 1.0 - facet.y));
    float lead = min(border, abs(facet.x - facet.y));
    float glass = smoothstep(0.014, 0.042, lead);
    vec3 palette = 0.55 + 0.41 * cos(6.283185 * (vec3(0.16, 0.47, 0.76) + h + lane * 0.14));
    float light = 0.32 + 0.38 * sqrt(amp) + 0.15 * wavelet + 0.1 * sin(TIME + h * 11.0);
    vec3 colour = mix(vec3(0.015, 0.02, 0.032), palette * light, glass);
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
