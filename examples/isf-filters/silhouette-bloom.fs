/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Grow bright silhouettes horizontally, soften their vertical halo, and tint the edge.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Bloom"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"radius","TYPE":"float","MIN":0.0,"MAX":6.0,"DEFAULT":4.0},
    {"NAME":"glow","TYPE":"float","MIN":0.0,"MAX":1.0,"DEFAULT":0.85}
  ],
  "PASSES":[
    {"TARGET":"spreadH","WIDTH":"$WIDTH/2","HEIGHT":"$HEIGHT/2"},
    {"TARGET":"softV","WIDTH":"$WIDTH/2","HEIGHT":"$HEIGHT/2"},
    {}
  ]
}*/
float lit(vec3 rgb) {
    return smoothstep(.20,.72,dot(rgb,vec3(.24,.65,.11)));
}
void main() {
    vec2 uv = isf_FragNormCoord;
    if (PASSINDEX == 0) {
        float brightest;
        for (float i=0.; i<=float(int(radius)); ++i) {
            vec2 offset = vec2(i * 1.65 / RENDERSIZE.x, 0.);
            float right = lit(IMG_NORM_PIXEL(inputImage,uv+offset).rgb);
            if (i == 0.) {
                brightest = right;
            } else {
                float left = lit(IMG_NORM_PIXEL(inputImage,uv-offset).rgb);
                brightest = max(brightest, max(right,left));
            }
        }
        gl_FragColor = vec4(vec3(brightest),1.);
    } else if (PASSINDEX == 1) {
        float span = float(int(radius));
        float center;
        float sum = 0.;
        for (float i=-1.*span; i<=span; ++i) {
            float sampleValue = IMG_NORM_PIXEL(spreadH,uv+vec2(0.,i*1.55/RENDERSIZE.y)).r;
            sum += sampleValue;
            if (i == 0.) {center = sampleValue;}
        }
        gl_FragColor = vec4(vec3(mix(sum/(2.*span+1.),center,.15)),1.);
    } else {
        vec4 source = IMG_THIS_NORM_PIXEL(inputImage);
        float energy = IMG_THIS_NORM_PIXEL(softV).r;
        float outside = max(0., energy - .45 * lit(source.rgb));
        vec3 color = mix(vec3(.17,.82,.98),vec3(.91,.27,.71),uv.y);
        gl_FragColor = vec4(source.rgb + glow * outside * color, source.a);
    }
}
