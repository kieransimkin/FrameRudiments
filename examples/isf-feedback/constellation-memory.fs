/*{"ISFVSN":"2.0","DESCRIPTION":"Audio-lit motes pull a fading constellation into a rotating, persistent orbit.",
"CREDIT":"FrameRudiments contributors","INPUTS":[{"NAME":"spec","TYPE":"audioFFT","MAX":256},{"NAME":"trail","TYPE":"float","DEFAULT":0.94,"MIN":0.0,"MAX":0.98},
{"NAME":"moteCount","TYPE":"long","DEFAULT":6,"VALUES":[4,6,8],"LABELS":["Four","Six","Eight"]}],
"PASSES":[{"TARGET":"constellation","PERSISTENT":true,"FLOAT":true,"WIDTH":"$WIDTH/2","HEIGHT":"$HEIGHT/2"},{}]}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    vec2 p = (uv - vec2(0.5)) * vec2(RENDERSIZE.x / RENDERSIZE.y, 1.0);
    if (PASSINDEX == 0) {
        vec2 m = uv - vec2(0.5);
        vec2 spin = vec2(m.x - 0.014 * m.y, m.y + 0.014 * m.x);
        vec3 color = IMG_NORM_PIXEL(constellation, 0.5 + spin * 1.004).rgb * trail;
        for (int i = 0; i < moteCount; i++) {
            float index = float(i) / float(moteCount);
            float theta = index * 6.2831853 + TIME * (2.17 + index);
            vec2 orbit = vec2(cos(theta), 0.73 * sin(theta)) * (0.14 + index * 0.23);
            float power = IMG_NORM_PIXEL(spec, vec2(0.012 + index * index * 0.21, 0.25)).r;
            float knot = exp(-length(p - orbit) * 37.0) * (0.28 + 2.6 * sqrt(power));
            color = max(color, knot * mix(vec3(0.12, 0.66, 1.0), vec3(1.0, 0.42, 0.56), index));
        }
        gl_FragColor = vec4(color, 1.0);
    } else {
        vec3 field = IMG_THIS_NORM_PIXEL(constellation).rgb;
        gl_FragColor = vec4(clamp(field + vec3(0.021, 0.033, 0.077), 0.0, 1.0), 1.0);
    }
}
