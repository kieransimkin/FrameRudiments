/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Duplex Columns: mirrored stereo spectrum bars with separate amber and ice channels.",
  "CREDIT": "FrameRudiments contributors",
  "CATEGORIES": [
    "Audio Visualizer",
    "Generator"
  ],
  "INPUTS": [
    {
      "NAME": "spectrum",
      "TYPE": "audioFFT",
      "MAX": 256
    }
  ]
}*/
void main() {
    vec2 p = isf_FragNormCoord;
    float col = floor(p.x * 40.0);
    float u = (col + 0.5) / 40.0;
    float bin = 0.001 + pow(u, 2.8) * 0.62;
    float low = IMG_NORM_PIXEL(spectrum, vec2(bin, 0.25)).r;
    float high = IMG_NORM_PIXEL(spectrum, vec2(bin, 0.75)).r;
    float well = abs(fract(p.x * 40.0) - 0.5);
    float wall = 1.0 - smoothstep(0.33, 0.46, well);
    float depth = abs(p.y - 0.5);
    float level = mix(high, low, step(0.5, p.y));
    float height = 0.012 + 0.43 * sqrt(level);
    float filled = (1.0 - smoothstep(height, height + 0.009, depth)) * wall;
    float led = 0.73 + 0.27 * step(0.25, fract(depth * 85.0));
    vec3 tint = mix(vec3(0.93, 0.44, 0.06), vec3(0.11, 0.68, 0.99), step(0.5, p.y));
    vec3 colour = vec3(0.02, 0.036, 0.059) + tint * filled * led + 0.05 * wall * tint;
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
