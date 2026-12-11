/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A 6-by-6 oppositely sheared dissolve with a briefly tinted centre.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Transition","Dissolve"],
  "INPUTS":[
    {"NAME":"startImage","TYPE":"image"},
    {"NAME":"endImage","TYPE":"image"},
    {"NAME":"progress","TYPE":"float","DEFAULT":0.0,"MIN":0.0,"MAX":1.0},
    {"NAME":"spread","TYPE":"float","DEFAULT":0.20,"MIN":0.0,"MAX":0.40}
  ]
}*/
vec4 outgoing(vec2 uv) {
    return IMG_NORM_PIXEL(startImage, uv);
}
vec4 incoming(vec2 uv) {
    return IMG_NORM_PIXEL(endImage, uv);
}
vec4 smear(vec2 uv) {
    if (progress <= 0.) { return outgoing(uv); }
    if (progress >= 1.) { return incoming(uv); }
    vec4 fromMean = vec4(0.);
    vec4 toMean = vec4(0.);
    float peak = 4. * progress * (1. - progress);
    float radius = spread * peak;
    for (int y=0; y<6; ++y) {
        for (int x=0; x<6; ++x) {
            vec2 cell = (vec2(float(x),float(y)) - 2.5) / 5.;
            vec2 offset = vec2(cell.x + .55 * cell.y, cell.y * .6) * radius;
            vec4 old = outgoing(uv + offset);
            fromMean += old;
            toMean += incoming(uv - offset);
        }
    }
    fromMean /= 36.;
    toMean /= 36.;
    fromMean.rgb *= mix(vec3(1.), vec3(.72, 1.08, 1.22), peak);
    toMean.rgb *= mix(vec3(1.), vec3(1.22, .89, .72), peak);
    return mix(fromMean, toMean, progress);
}
void main() {
    gl_FragColor = smear(isf_FragNormCoord);
}
