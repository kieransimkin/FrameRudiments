/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Ceramic Chladni: stereo tone energy rearranges sand-like nodal patterns on a circular plate.",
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
    float u = 0.002 + r * r * 0.4;
    float left = IMG_NORM_PIXEL(spectrum, vec2(u, 0.25)).r;
    float right = IMG_NORM_PIXEL(spectrum, vec2(u, 0.75)).r;
    float waveform = IMG_NORM_PIXEL(wave, vec2(0.5 + 0.5 * cos(a), 0.25)).r - 0.5;
    float f = sin((29.0 + left * 26.0) * p.x + waveform * 0.8) * sin(19.0 * p.y);
    float g = sin((29.0 + right * 26.0) * p.y) * sin(19.0 * p.x + 0.4 * sin(TIME));
    float node = exp(-15.0 * abs(f - g));
    float boundary = 1.0 - smoothstep(0.401, 0.406, r);
    float rim = exp(-230.0 * abs(r - 0.411));
    vec3 clay = vec3(0.073, 0.047, 0.035) + node * vec3(0.84, 0.57, 0.26);
    vec3 colour = mix(vec3(0.027, 0.026, 0.042), clay, boundary) + rim * vec3(0.53, 0.33, 0.2);
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
