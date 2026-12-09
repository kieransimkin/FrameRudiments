/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A slit of light drags red, green and blue phosphor across the next shot.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Transition"],
  "INPUTS":[
    {"NAME":"startImage","TYPE":"image"},
    {"NAME":"endImage","TYPE":"image"},
    {"NAME":"progress","TYPE":"float","MIN":0,"MAX":1},
    {"NAME":"trail","TYPE":"float","DEFAULT":0.86,"MIN":0,"MAX":0.96}
  ],
  "PASSES":[
    {"TARGET":"phosphorHistory","PERSISTENT":true,"FLOAT":true,"WIDTH":"$WIDTH/2","HEIGHT":"$HEIGHT/2"},
    {}
  ]
}*/
vec2 unitSignal(vec2 value) { return clamp(value, vec2(0.0), vec2(1.0)); }
vec3 unitSignal(vec3 value) { return clamp(value, vec3(0.0), vec3(1.0)); }

void main() {
    vec2 uv = isf_FragNormCoord;
    vec4 a = IMG_THIS_NORM_PIXEL(startImage);
    vec4 b = IMG_THIS_NORM_PIXEL(endImage);
    float scan = uv.x + (uv.y - 0.5) * 0.32;
    float edge = mix(-0.19, 1.19, progress);
    float mixWeight = 1.0 - smoothstep(edge - 0.018, edge + 0.018, scan);
    if (PASSINDEX == 0) {
        if (progress <= 0.0 || progress >= 1.0) {
            gl_FragColor = vec4(0.0);
        } else {
            float beam = 1.0 - smoothstep(0.005, 0.071, abs(scan - edge));
            vec3 exposure = unitSignal(b.rgb * b.a + vec3(0.14, 0.26, 0.40));
            vec2 previous = unitSignal(uv - vec2(0.004, 0.007));
            vec3 memory = IMG_NORM_PIXEL(phosphorHistory, previous).rgb;
            gl_FragColor = vec4(max(exposure * beam, memory * trail), 1.0);
        }
    } else if (progress <= 0.0) {
        gl_FragColor = a;
    } else if (progress >= 1.0) {
        gl_FragColor = b;
    } else {
        float alpha = mix(a.a, b.a, mixWeight);
        vec3 base = mix(a.rgb * a.a, b.rgb * b.a, mixWeight) / max(alpha, 0.00001);
        vec3 glow = IMG_THIS_NORM_PIXEL(phosphorHistory).rgb;
        gl_FragColor = vec4(unitSignal(base + glow * 0.78), alpha);
    }
}
