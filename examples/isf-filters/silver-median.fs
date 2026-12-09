/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A split comparison of the source and a silver print with median-smoothed grain.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Blur"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"radius","TYPE":"float","DEFAULT":5.0,"MIN":0.0,"MAX":8.0}
  ]
}*/
#define compare(a,b) saved = a; a = min(a,b); b = max(saved,b);
#define middle(a,b,c) compare(a,b); compare(b,c); compare(a,b);
void main() {
    vec4 samples[9];
    for (int x=-1; x<=1; ++x) {
        for (int y=-1; y<=1; ++y) {
            vec2 offset = vec2(float(x),float(y));
            samples[(x+1)*3+(y+1)] = IMG_PIXEL(inputImage,gl_FragCoord.xy+offset*radius);
        }
    }
    vec4 saved;
    middle(samples[0],samples[1],samples[2]);
    middle(samples[3],samples[4],samples[5]);
    middle(samples[6],samples[7],samples[8]);
    middle(samples[1],samples[4],samples[7]);
    vec4 plate = IMG_THIS_NORM_PIXEL(inputImage);
    vec4 middleTone = samples[4];
    float grain = dot(abs(plate.rgb-middleTone.rgb),vec3(.26,.62,.12));
    float tone = dot(middleTone.rgb,vec3(.25,.55,.20));
    vec3 silver = mix(vec3(.018,.026,.044),vec3(.83,.89,1.),pow(tone,.59));
    silver += .18 * grain * vec3(.95,.42,.18);
    float division = .45 + .18*sin(TIME*1.4);
    float reveal = smoothstep(division-.012,division+.012,isf_FragNormCoord.x);
    gl_FragColor = vec4(mix(plate.rgb,silver,reveal),plate.a);
}
