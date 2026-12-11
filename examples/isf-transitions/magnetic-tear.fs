/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Magnetic tape bands drag the two images apart as their colour channels split.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Transition","Glitch"],
  "INPUTS":[
    {"NAME":"startImage","TYPE":"image"},
    {"NAME":"endImage","TYPE":"image"},
    {"NAME":"progress","TYPE":"float","DEFAULT":0.0,"MIN":0.0,"MAX":1.0},
    {"NAME":"strength","TYPE":"float","DEFAULT":0.8,"MIN":0.0,"MAX":1.0}
  ]
}*/
float bandNoise(float a, float t) {
    return fract(sin(a * 13.371 + t * 0.91) * 15609.72);
}
vec4 tear(vec2 uv) {
    if (progress <= 0.) {return IMG_NORM_PIXEL(startImage,uv);}
    if (progress >= 1.) {return IMG_NORM_PIXEL(endImage,uv);}
    float energy = 4. * progress * (1. - progress) * strength;
    float band = floor(uv.y * 26.);
    float head = floor(TIME * 14.);
    float drift = (bandNoise(band,head)-.5) * energy;
    float gate = smoothstep(.2,.83,bandNoise(band+2.,head));
    float offset = drift * (.06 + .32*gate);
    vec2 st = uv + vec2(offset*(1.-progress),0.);
    vec2 en = uv - vec2(offset*progress,0.);
    vec2 chroma = vec2(sign(drift)*.021*energy,0.);
    vec4 a = IMG_NORM_PIXEL(startImage,st);
    vec4 b = IMG_NORM_PIXEL(endImage,en);
    a.r = IMG_NORM_PIXEL(startImage,st+chroma).r;
    b.b = IMG_NORM_PIXEL(endImage,en-chroma).b;
    float cut = smoothstep(-.19,.19,progress-uv.y + drift*.75);
    return mix(a,b,mix(progress,cut,.75*energy));
}
void main() {
    gl_FragColor = tear(isf_FragNormCoord);
}
