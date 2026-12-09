/*{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Liquid Chrome: audio refracts an interference surface into fluid metallic pools.",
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
    float l = IMG_NORM_PIXEL(wave, vec2(p.x, 0.25)).r - 0.5;
    float r = IMG_NORM_PIXEL(wave, vec2(p.y, 0.75)).r - 0.5;
    float x = p.x + 0.44 * l;
    float y = p.y + 0.44 * r;
    float plane = sin(16.0 * x + 2.9 * sin(9.0 * y) + TIME * 0.83);
    float mirror = cos(17.0 * y - 3.2 * cos(11.0 * x) - TIME * 0.56);
    float crest = smoothstep(0.38, 0.77, abs(0.53 * plane + 0.47 * mirror));
    float glint = pow(max(0.0, 0.48 * plane + 0.52 * mirror), 8.0);
    vec3 deep = mix(vec3(0.032, 0.07, 0.14), vec3(0.23, 0.09, 0.31), 0.5 + 0.5 * plane);
    vec3 metal = mix(vec3(0.17, 0.66, 0.69), vec3(0.73, 0.57, 0.35), 0.5 + 0.5 * mirror);
    vec3 colour = mix(deep, metal, crest) + glint * vec3(0.63, 0.66, 0.78);
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
