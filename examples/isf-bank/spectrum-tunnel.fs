/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Spectrum Tunnel: a travelling radial tunnel with audio-driven warp and highlights.",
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
    float r = max(0.009, length(p));
    float a = atan(p.y, p.x + 0.00001);
    float u = 0.5 + 0.5 * cos(a);
    float left = IMG_NORM_PIXEL(spectrum, vec2(0.003 + u * u * 0.31, 0.25)).r;
    float right = IMG_NORM_PIXEL(spectrum, vec2(0.003 + u * u * 0.31, 0.75)).r;
    float wavelet = IMG_NORM_PIXEL(wave, vec2(u, 0.25)).r - 0.5;
    float rail = abs(fract((a + 0.22 * wavelet) * 2.54648 + TIME * 0.13) - 0.5);
    float band = abs(fract(0.48 / r - TIME * 0.68 + left - right) - 0.5);
    float ink = smoothstep(0.436, 0.495, max(rail, band));
    float depth = smoothstep(0.022, 0.21, r);
    vec3 tint = mix(vec3(0.21, 0.43, 0.99), vec3(0.94, 0.12, 0.47), u);
    vec3 colour = vec3(0.019, 0.012, 0.042) + (0.16 + ink * 0.64) * depth * tint;
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
