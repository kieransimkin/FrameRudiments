/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Vectorscope Rose: a stereophonic waveform-scanned rosette with split violet petals.",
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
    }
  ]
}*/
void main() {
    vec2 p = (isf_FragNormCoord - vec2(0.5)) * vec2(RENDERSIZE.x / RENDERSIZE.y, 1.0);
    float a = atan(p.y, p.x + 0.00001);
    float r = length(p);
    float u = fract((a / 6.283185) + 0.5 + TIME * 0.035);
    float l = IMG_NORM_PIXEL(wave, vec2(u, 0.25)).r - 0.5;
    float b = IMG_NORM_PIXEL(wave, vec2(1.0 - u, 0.75)).r - 0.5;
    float petal = abs(sin(4.0 * a + TIME * 0.19));
    float inner = 0.08 + 0.25 * petal + 0.13 * l;
    float outer = 0.09 + 0.29 * petal + 0.13 * b;
    float face = exp(-130.0 * abs(r - inner)) + 0.26 * exp(-20.0 * abs(r - inner));
    float edge = exp(-100.0 * abs(r - outer));
    vec3 colour = vec3(0.04, 0.014, 0.068) + face * vec3(0.84, 0.18, 0.61) + edge * vec3(0.26, 0.76, 0.99);
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
