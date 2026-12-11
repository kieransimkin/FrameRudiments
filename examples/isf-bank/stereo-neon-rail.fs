/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Stereo Neon Rail: independent wave traces run on two illuminated rails.",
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
    vec2 p = isf_FragNormCoord;
    float left = IMG_NORM_PIXEL(wave, vec2(p.x, 0.25)).r - 0.5;
    float right = IMG_NORM_PIXEL(wave, vec2(p.x, 0.75)).r - 0.5;
    float a = abs(p.y - 0.64 - 0.26 * left);
    float b = abs(p.y - 0.36 - 0.26 * right);
    float grid = abs(fract(p.x * 28.0 - TIME * 0.45) - 0.5);
    float trace = exp(-160.0 * a) + 0.27 * exp(-30.0 * a);
    float echo = exp(-160.0 * b) + 0.27 * exp(-30.0 * b);
    vec3 background = vec3(0.015, 0.025, 0.065) + 0.04 * step(0.47, grid);
    vec3 colour = background + trace * vec3(0.12, 0.93, 0.97) + echo * vec3(0.92, 0.24, 0.6);
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
