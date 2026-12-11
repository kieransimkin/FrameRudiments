/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Low-resolution copper and cyan bloom separated into three directional passes.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Bloom"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"halo","TYPE":"float","MIN":0.0,"MAX":1.0,"DEFAULT":0.76}
  ],
  "PASSES":[
    {"TARGET":"bloomX","WIDTH":"$WIDTH/2","HEIGHT":"$HEIGHT/2"},
    {"TARGET":"bloomY","WIDTH":"$WIDTH/2","HEIGHT":"$HEIGHT/2"},
    {"TARGET":"bloomDiag","WIDTH":"$WIDTH/2","HEIGHT":"$HEIGHT/2"},
    {}
  ]
}*/
vec3 highlights(vec3 c) {
    float luma = dot(c, vec3(.24,.65,.11));
    return c * smoothstep(.18,.68,luma);
}
void main() {
    vec2 uv = isf_FragNormCoord;
    if (PASSINDEX == 0) {
        vec3 sum = vec3(0.);
        float weight = 0.;
        for (int k = -7; k <= 7; ++k) {
            float f = float(k);
            vec2 delta = vec2(f, 0.) * 1.3 / RENDERSIZE;
            float w = 8. - abs(f);
            vec3 tap = IMG_NORM_PIXEL(inputImage, uv + delta).rgb;
            vec3 light = highlights(tap);
            sum += w * light;
            weight += w;
        }
        gl_FragColor = vec4(sum / weight, 1.);
    } else if (PASSINDEX == 1) {
        vec3 sum = vec3(0.);
        float weight = 0.;
        for (int k = -7; k <= 7; ++k) {
            float f = float(k);
            vec2 delta = vec2(0.,f) * 1.3 / RENDERSIZE;
            float w = 8. - abs(f);
            vec3 tap = IMG_NORM_PIXEL(bloomX, uv + delta).rgb;
            sum += w * tap;
            weight += w;
        }
        gl_FragColor = vec4(sum / weight, 1.);
    } else if (PASSINDEX == 2) {
        vec3 sum = vec3(0.);
        float weight = 0.;
        for (int k = -7; k <= 7; ++k) {
            float f = float(k);
            vec2 delta = vec2(f, f) * 1.9 / RENDERSIZE;
            float w = 8. - abs(f);
            vec3 tap = IMG_NORM_PIXEL(bloomY, uv + delta).rgb;
            sum += w * tap;
            weight += w;
        }
        gl_FragColor = vec4(sum / weight, 1.);
    } else {
        vec4 source = IMG_THIS_NORM_PIXEL(inputImage);
        vec3 tight = IMG_THIS_NORM_PIXEL(bloomY).rgb;
        vec3 wide = IMG_THIS_NORM_PIXEL(bloomDiag).rgb;
        vec3 copper = tight * vec3(1.48,.52,.24);
        vec3 cyan = wide * vec3(.23,.80,1.32);
        gl_FragColor = vec4(source.rgb + halo * (copper + cyan), source.a);
    }
}
