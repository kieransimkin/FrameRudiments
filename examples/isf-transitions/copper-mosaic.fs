/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Offset copper tile seams carry a wave of turning glass from one clip to the next.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Transition","Tiles"],
  "INPUTS":[
    {"NAME":"startImage","TYPE":"image"},
    {"NAME":"endImage","TYPE":"image"},
    {"NAME":"progress","TYPE":"float","DEFAULT":0.0,"MIN":0.0,"MAX":1.0}
  ]
}*/
#define QUADRATIC(X) X*X
#define CUBIC(X) X*X*X
void main() {
    vec2 uv = isf_FragNormCoord;
    if (progress <= 0.) {
        gl_FragColor = IMG_NORM_PIXEL(startImage, uv);
    } else if (progress >= 1.) {
        gl_FragColor = IMG_NORM_PIXEL(endImage, uv);
    } else {
        vec2 grid = uv * vec2(8., 6.);
        grid.x += .5 * mod(floor(grid.y),2.);
        vec2 cell = floor(grid);
        vec2 local = fract(grid);
        float delay = .38 * (cell.x/8.) + .24 * cell.y/6.;
        float phase = clamp((progress-delay)/.32,0.,1.);
        float travel = (QUADRATIC(phase)) * (3. - 2.*phase);
        float glint = CUBIC((sin(travel*3.14159265)));
        float offset = 0.038 * glint * sign(.5-local.x);
        vec2 samplePoint = clamp(uv + vec2(offset,.01*glint*(local.y-.5)),0.,1.);
        vec4 a = IMG_NORM_PIXEL(startImage,samplePoint);
        vec4 b = IMG_NORM_PIXEL(endImage,samplePoint);
        float reveal = smoothstep(.35,.65,travel);
        vec4 colour = mix(a,b,reveal);
        float edge = 1. - smoothstep(.03,.14,min(local.x,1.-local.x));
        colour.rgb += glint * edge * vec3(.48,.22,.10);
        gl_FragColor = vec4(clamp(colour.rgb,0.,1.),colour.a);
    }
}
