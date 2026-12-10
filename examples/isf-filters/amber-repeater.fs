/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Six staggered copies of the same plate, wrapped on a padded lattice.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Tile","Color"],
  "INPUTS":[{"NAME":"inputImage","TYPE":"image"}]
}*/
vec2 wrapPlate(vec2 loc, float zl, vec2 c, float p) {
    vec2 returnMe = loc;
    float zoomMult = (1.0/zl);
    vec2 modifiedCenter = 2.0*(1.0+p)*c/RENDERSIZE-(1.0+p);
    float modifiedPadding = p;
    returnMe.x = (returnMe.x)*zoomMult + p/2.0 - modifiedCenter.x;
    returnMe.y = (returnMe.y)*zoomMult + p/2.0 - modifiedCenter.y;
    returnMe.x = mod(returnMe.x,1.0+modifiedPadding) - p/2.0;
    returnMe.y = mod(returnMe.y,1.0+modifiedPadding) - p/2.0;
    return returnMe;
}
void main() {
    vec3 accumulation = vec3(.014,.020,.048);
    float base = .45;
    float fade = -.043;
    for (int i=0; i<6; ++i) {
        float k = float(i);
        float opacity = base + fade * float(i);
        opacity = clamp(opacity,0.0,1.0);
        float drift = TIME*.48 + k*.58;
        vec2 center = RENDERSIZE * (vec2(.5) + vec2(.18*sin(drift),.16*cos(drift*1.3)));
        vec2 uv = wrapPlate(isf_FragNormCoord, .83-.090*k, center, .16+.015*k);
        if (uv.x >= 0. && uv.y >= 0. && uv.x <= 1. && uv.y <= 1.) {
            vec3 plate = IMG_NORM_PIXEL(inputImage,uv).rgb;
            float energy = max(plate.r,max(plate.g,plate.b));
            vec3 grade = mix(vec3(.19,.75,.94),vec3(1.,.58,.2),k/5.);
            accumulation += plate*opacity*.22 + grade*energy*energy*opacity;
        }
    }
    gl_FragColor = vec4(clamp(accumulation,0.,1.),1.);
}
