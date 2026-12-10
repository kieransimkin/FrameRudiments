/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Finds the dominant shadows and highlights in two bounded histogram windows.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Color","Histogram"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"sourceHistogram","TYPE":"image"},
    {"NAME":"minStart","TYPE":"float","MIN":0,"MAX":0.25,"DEFAULT":0.055},
    {"NAME":"midRange","TYPE":"float","MIN":0,"MAX":0.5,"DEFAULT":0.25}
  ],
  "PASSES":[
    {"TARGET":"tones","WIDTH":"2","HEIGHT":"1","FLOAT":true},
    {"TARGET":"held","WIDTH":"2","HEIGHT":"1","FLOAT":true,"PERSISTENT":true},
    {}
  ]
}*/
void main() {
    vec4 answer = vec4(0.,0.,0.,1.);
    if (PASSINDEX == 0) {
        int rangeLength = 128 - int(midRange * 127.0);
        int rangeStart = (isf_FragNormCoord.x < 0.5) ? int(minStart * 256.0) : 256 - rangeLength;
        float strongest = -1.;
        float center = 0.;
        for (int i=rangeStart; i<rangeStart + rangeLength; ++i) {
            float count = IMG_PIXEL(sourceHistogram,vec2(float(i)+.5,.5)).r;
            if (count >= strongest) {
                strongest = count;
                center = float(i)/255.;
            }
        }
        answer.r = center;
    } else if (PASSINDEX == 1) {
        float sampleValue = IMG_THIS_PIXEL(tones).r;
        float history = IMG_THIS_PIXEL(held).r;
        answer.r = FRAMEINDEX == 0 ? sampleValue : mix(history,sampleValue,.16);
    } else {
        vec4 plate = IMG_THIS_PIXEL(inputImage);
        float dark = IMG_PIXEL(held,vec2(.5,.5)).r;
        float light = IMG_PIXEL(held,vec2(1.5,.5)).r;
        float bright = dot(plate.rgb,vec3(.2126,.7152,.0722));
        float split = mix(dark,light,.43);
        float ink = smoothstep(max(0.,split-.07),split+.07,bright);
        vec3 plum = vec3(.042,.018,.098) + bright*.17*vec3(.70,.24,1.);
        vec3 ember = vec3(.86,.31,.15) + bright*.18*vec3(.40,1.,.34);
        answer = vec4(mix(plum,ember,ink),plate.a);
    }
    gl_FragColor = answer;
}
