/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A spectrum-lit ribbon remembers the last 32 positions.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Drawing","Feedback","Audio"],
  "INPUTS":[
    {"NAME":"wave","TYPE":"audioFFT","MAX":128},
    {"NAME":"trailCount","TYPE":"float","MIN":1,"MAX":32,"DEFAULT":32},
    {"NAME":"startSize","TYPE":"float","MIN":0,"MAX":0.5,"DEFAULT":0.049},
    {"NAME":"endSize","TYPE":"float","MIN":0,"MAX":0.5,"DEFAULT":0.012},
    {"NAME":"startColor","TYPE":"color","DEFAULT":[0.99,0.54,0.18,1]},
    {"NAME":"endColor","TYPE":"color","DEFAULT":[0.18,0.37,0.82,1]}
  ],
  "PASSES":[
    {"TARGET":"pointsBuffer","WIDTH":"$trailCount","HEIGHT":"1","PERSISTENT":true},
    {}
  ]
}*/
float drawCircle(vec2 pt, vec2 circlePosition, float circleSize) {
    if (distance(pt, circlePosition)<circleSize) {
        return distance(pt, circlePosition) / circleSize;
    }
    return 0.0;
}
void main() {
    vec4 returnMe = vec4(0.);
    if (PASSINDEX == 0) {
        vec2 loc = isf_FragNormCoord;
        float spacing = 1.0 / floor(trailCount);
        if (loc.x < spacing) {
            float t = TIME*1.28;
            float low = IMG_NORM_PIXEL(wave,vec2(.11,.5)).r;
            vec2 point = vec2(.5 + .29*sin(t*1.34),.50 + .33*cos(t*1.78));
            point.y += clamp(low,.0,.24)*.36;
            returnMe = vec4(point,1.,1.);
        } else {
            returnMe = IMG_NORM_PIXEL(pointsBuffer,vec2(loc.x-spacing,loc.y));
        }
    } else if (PASSINDEX == 1) {
        float inCircle = 0.0;
        float aspectRatio = RENDERSIZE.x / RENDERSIZE.y;
        vec2 loc = isf_FragNormCoord * aspectRatio;
        float trailFloor = floor(trailCount);
        int j = 0;
        float val = 1.0 / (trailFloor-1.0);
        for (int i=0; i<32; ++i) {
            float cSize = mix(startSize,endSize,float(i)/trailFloor);
            vec2 pos = vec2(float(i)*val,0.5);
            vec4 ptInfo = IMG_NORM_PIXEL(pointsBuffer,pos);
            if (ptInfo.g > 0.0)
                inCircle += drawCircle(loc,ptInfo.xy*aspectRatio,cSize);
            if (inCircle > 0.0) {
                j = i;
                break;
            }
            if (i == int(trailCount)) {
                j = i;
                break;
            }
        }
        if (inCircle > 0.0) {
            returnMe = mix(startColor,endColor,float(j)/floor(trailCount));
            float rim = smoothstep(.58,.95,inCircle);
            returnMe.rgb *= mix(1.0,.42,rim);
        }
    }
    gl_FragColor = returnMe;
}
