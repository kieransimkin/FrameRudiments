/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A rolling blue-tinted band of television noise tunes into the next shot.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Transition"],
  "INPUTS":[
    {"NAME":"startImage","TYPE":"image"},
    {"NAME":"endImage","TYPE":"image"},
    {"NAME":"progress","TYPE":"float","MIN":0,"MAX":1},
    {"NAME":"interference","TYPE":"float","DEFAULT":0.85,"MIN":0,"MAX":1}
  ]
}*/
highp float signalNoise(in highp vec2 uv) {
    vec2 cell = floor(uv * RENDERSIZE);
    float phase = floor(progress * 48.0);
    float total = 0.0;
    for (float row = -1.0; row <= 1.0; ++row)
    for (float col = -1.0; col <= 1.0; ++col) {
        vec2 tap = cell + vec2(col, row) + vec2(phase, phase * 7.0);
        float grain = fract(sin(dot(tap, vec2(12.9898, 78.233))) * 43758.5453);
        float centre = (row == 0.0 && col == 0.0) ? 4.0 : 1.0;
        total += centre * grain;
    }
    return total / 12.0;
}

void main() {
    vec4 a = IMG_THIS_NORM_PIXEL(startImage);
    vec4 b = IMG_THIS_NORM_PIXEL(endImage);
    if (progress <= 0.0) {
        gl_FragColor = a;
    } else if (progress >= 1.0) {
        gl_FragColor = b;
    } else {
        vec2 uv = isf_FragNormCoord;
        float roll = mix(-0.12, 1.12, progress);
        float displacement = roll - uv.y + sin(uv.x * 45.0) * 0.006;
        float tint = smoothstep(-0.025, 0.025, displacement);
        float band = 1.0 - smoothstep(0.009, 0.11, abs(displacement));
        float scan = 0.65 + 0.35 * cos(gl_FragCoord.y * 2.0944);
        float alpha = mix(a.a, b.a, tint);
        vec3 colour = mix(a.rgb * a.a, b.rgb * b.a, tint) / max(alpha, 0.00001);
        vec3 staticBlue = vec3(0.11, 0.27, 0.49) + signalNoise(uv) * scan * vec3(0.70, 0.73, 0.75);
        gl_FragColor = vec4(mix(colour, staticBlue, interference * band), alpha);
    }
}
