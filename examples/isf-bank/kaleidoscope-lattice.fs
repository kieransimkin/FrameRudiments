/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Kaleidoscope Lattice: twelve mirrored diamond facets bend to stereo waveform and bass.",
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
    vec2 p = (isf_FragNormCoord - vec2(0.5)) * vec2(RENDERSIZE.x / RENDERSIZE.y, 1.0);
    float r = length(p);
    float a = atan(p.y, p.x + 0.00001);
    float fold = abs(fract(a * 1.90986 + TIME * 0.11) - 0.5);
    float ink = IMG_NORM_PIXEL(wave, vec2(fract(r * 1.93), 0.25)).r - 0.5;
    float bass = IMG_NORM_PIXEL(spectrum, vec2(0.009 + fold * 0.06, 0.75)).r;
    vec2 q = vec2(fold * 4.1, r * 11.0 + ink * 1.4 + bass * 1.23);
    vec2 cell = abs(fract(q) - vec2(0.5));
    float border = exp(-27.0 * abs(cell.x + cell.y - 0.43));
    float pupil = exp(-20.0 * length(cell));
    vec3 tint = mix(vec3(0.86, 0.21, 0.42), vec3(0.21, 0.72, 0.96), step(0.31, fold));
    vec3 colour = vec3(0.036, 0.014, 0.057) + (border * 0.63 + pupil) * tint * exp(-1.05 * r);
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
