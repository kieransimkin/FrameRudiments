/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A rotating FFT beam draws a persistent polar spectrum.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Audio","Feedback"],
  "INPUTS":[
    {"NAME":"bands","TYPE":"audioFFT","MAX":256},
    {"NAME":"advance","TYPE":"float","DEFAULT":0.026,"MIN":0,"MAX":0.05},
    {"NAME":"memory","TYPE":"float","DEFAULT":0.992,"MIN":0,"MAX":1}
  ],
  "PASSES":[
    {"TARGET":"heading","WIDTH":"1","HEIGHT":"1","PERSISTENT":true,"FLOAT":true},
    {"TARGET":"polar","PERSISTENT":true,"FLOAT":true},
    {}
  ]
}*/
void main() {
    float phase = IMG_PIXEL(heading, vec2(0.,0.)).r;
    if (PASSINDEX == 0) {
        gl_FragColor = vec4(mod(phase + advance, 6.2831853), 0., 0., 1.);
        return;
    }
    vec2 pt = (isf_FragNormCoord - .5) * vec2(RENDERSIZE.x / RENDERSIZE.y, 1.) * 2.;
    float r = length(pt);
    vec2 headingVector = vec2(sin(phase),cos(phase));
    float aim = dot(headingVector,pt) / max(r,.0001);
    vec3 color = IMG_THIS_PIXEL(polar).rgb;
    if (PASSINDEX == 1) {
        color *= memory;
        if (aim > .9985 && r > .10 && r < .90) {
            float frequency = pow(clamp((r-.1)/.8,0.,1.),2.);
            float level = min(1.,sqrt(max(0.,IMG_NORM_PIXEL(bands,vec2(frequency,.5)).r))*2.3);
            vec3 signal = mix(vec3(.13,.64,.83),vec3(1.,.34,.11),frequency);
            color = max(color,signal*level);
        }
    } else {
        color = pow(max(color,vec3(0.)),vec3(.63));
        float ring = 1. - smoothstep(.01,.035,abs(fract((r-.10)*10.)-.5));
        if (r > .10 && r < .90) {
            color += ring*vec3(.058,.091,.12) + smoothstep(.999,.9999,aim)*vec3(.10,.24,.29);
        }
    }
    gl_FragColor = vec4(color,1.);
}
