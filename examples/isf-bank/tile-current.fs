/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Cyan and copper diagonal tiles breathe with the spectrum.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Audio","Geometry"],
  "INPUTS":[
    {"NAME":"bands","TYPE":"audioFFT","MAX":64},
    {"NAME":"tSize","TYPE":"float","DEFAULT":0.115,"MIN":0,"MAX":1}
  ]
}*/
vec3 plate(vec2 p) {
    vec2 grid = floor(p);
    vec2 subuv = fract(p);
    float dnoise = fract(sin(dot(grid,vec2(12.9898,78.233))) * 43758.5453);
    float shade = 0.;
    float df;
    float check = dnoise;
    if (check <= .25) {
        df = subuv.x - subuv.y;
    } else if (check <= .5) {
        df = 1. - subuv.y - subuv.x;
    } else if (check <= .75) {
        df = subuv.y - subuv.x;
    } else if (check <= 1.) {
        df = subuv.y - 1. + subuv.x;
    }
    shade = smoothstep(.0, -.02, df);
    float band = IMG_NORM_PIXEL(bands,vec2(.05 + .65 * fract(grid.x*.073),.5)).r;
    float swell = .5 + .5*sin(grid.x*.45 + grid.y*.75 - TIME*3.8);
    float rim = 1. - smoothstep(.01,.14,abs(df));
    vec3 sea = vec3(.025,.24,.31) * (.8+.7*swell);
    vec3 copper = mix(vec3(.51,.16,.06),vec3(.98,.74,.25),clamp(.30*swell+4.*band,0.,1.));
    return mix(sea,copper,shade) + rim*(.05 + .17*swell)*vec3(.35,.78,1.);
}
void main() {
    float fScale = (tSize == 0.0) ? max(RENDERSIZE.x,RENDERSIZE.y) : 1.0 / tSize;
    vec2 uv = (gl_FragCoord.xy - 0.5 * RENDERSIZE.xy) / min(RENDERSIZE.y, RENDERSIZE.x);
    uv *= fScale;
    uv += vec2(TIME*.21, -TIME*.13);
    gl_FragColor = vec4(plate(uv),1.);
}
