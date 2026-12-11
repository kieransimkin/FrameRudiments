/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Grades footage using a two-pixel scan of its pinned luminance histogram.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Color","Histogram"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"sourceHistogram","TYPE":"image"}
  ],
  "PASSES":[
    {"TARGET":"limits","WIDTH":"2","HEIGHT":"1","FLOAT":true},
    {"TARGET":"tracked","WIDTH":"2","HEIGHT":"1","FLOAT":true,"PERSISTENT":true},
    {}
  ]
}*/
void main() {
    vec4 result = vec4(0.,0.,0.,1.);
    if (PASSINDEX == 0) {
        bool low = isf_FragNormCoord.x < .5;
        float mass = 0.;
        float position = low ? 0. : 1.;
        for (int i=0; i<256; ++i) {
            int bin = low ? i : 255-i;
            float frequency = IMG_PIXEL(sourceHistogram,vec2(float(bin)+.5,.5)).r;
            mass += frequency;
            if (mass > (low ? .18 : .055)) {
                position = float(bin)/255.;
                break;
            }
        }
        result.r = position;
    } else if (PASSINDEX == 1) {
        float now = IMG_THIS_PIXEL(limits).r;
        float prev = IMG_THIS_PIXEL(tracked).r;
        result.r = FRAMEINDEX == 0 ? now : mix(prev,now,.24);
    } else {
        float low = IMG_PIXEL(tracked,vec2(.5,.5)).r;
        float high = IMG_PIXEL(tracked,vec2(1.5,.5)).r;
        vec4 source = IMG_THIS_PIXEL(inputImage);
        float luma = dot(source.rgb,vec3(.2126,.7152,.0722));
        float level = smoothstep(low,max(low+.05,high),luma);
        vec3 dark = vec3(.016,.035,.076);
        vec3 lamp = vec3(1.,.67,.24);
        result = vec4(mix(dark,lamp,level) + source.rgb*.14,source.a);
    }
    gl_FragColor = result;
}
