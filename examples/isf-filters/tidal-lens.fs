/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A shifting water-glass lens. Deliberately retains an invalid archival bend default to demonstrate explicit binding.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Distortion Effect"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"bend","TYPE":"float","DEFAULT":0.0,"MIN":0.1,"MAX":0.9}
  ]
}*/
vec2 turn(vec2 point, float angle) {
    float c = cos(angle);
    float s = sin(angle);
    return vec2(c*point.x - s*point.y, s*point.x + c*point.y);
}
void main() {
    vec2 p = isf_FragNormCoord - .5;
    float d = length(p);
    float tide = sin(d*26. - TIME*4.);
    float rim = 1. - smoothstep(.35,.68,d);
    vec2 current = turn(p, bend * tide * rim);
    vec2 uv = .5 + current * (1. + rim*.075*tide);
    vec4 mid = IMG_NORM_PIXEL(inputImage, clamp(uv,0.,1.));
    vec3 nearInk = IMG_NORM_PIXEL(inputImage, clamp(uv + current*.06*rim,0.,1.)).rgb;
    vec3 farInk = IMG_NORM_PIXEL(inputImage, clamp(uv - current*.06*rim,0.,1.)).rgb;
    vec3 glass = vec3(nearInk.r, mid.g, farInk.b);
    glass += vec3(.07,.28,.31) * rim * pow(.5+.5*tide,7.);
    gl_FragColor = vec4(clamp(glass,0.,1.),mid.a);
}
