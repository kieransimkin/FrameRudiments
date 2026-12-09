/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A radial rush gathers gold at the centre of a timed cut.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Transition","Blur"],
  "INPUTS":[
    {"NAME":"startImage","TYPE":"image"},
    {"NAME":"endImage","TYPE":"image"},
    {"NAME":"progress","TYPE":"float","DEFAULT":0.0,"MIN":0.0,"MAX":1.0}
  ]
}*/
vec3 pairedTap(vec2 point, float blend) {
    return mix(IMG_NORM_PIXEL(startImage, point).rgb, IMG_NORM_PIXEL(endImage, point).rgb, blend);
}
void main() {
    vec2 uv = isf_FragNormCoord;
    if (progress <= 0.) {
        gl_FragColor = IMG_NORM_PIXEL(startImage, uv);
    } else if (progress >= 1.) {
        gl_FragColor = IMG_NORM_PIXEL(endImage, uv);
    } else {
        vec2 centre = vec2(mix(.36,.64,progress),.47);
        vec2 toward = centre - uv;
        float pulse = sin(3.14159265*progress);
        float strength = .52*pulse;
        float offset = fract(sin(dot(uv,vec2(19.1,72.7)))*39541.8);
        float blend = smoothstep(.15,.85,progress);
        vec3 colour = vec3(0.);
        float total = 0.;
        for (float stepIndex = 0.; stepIndex <= 40.; ++stepIndex) {
            float fraction = (stepIndex + offset) / 40.;
            float weight = 4. * (fraction - fraction * fraction);
            colour += pairedTap(uv + toward * fraction * strength, blend) * weight;
            total += weight;
        }
        vec3 gold = vec3(.12,.059,.012)*pulse*pulse*(1.-smoothstep(.0,.66,length(toward)));
        gl_FragColor = vec4(clamp(colour/total+gold,0.,1.),1.);
    }
}
