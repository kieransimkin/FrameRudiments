/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Four angled inks leave overlapping dots on warm paper.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Print","Halftone"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"gridSize","TYPE":"float","MIN":3,"MAX":30,"DEFAULT":6.25}
  ]
}*/
vec4 RGBAtoCMYK(vec4 inColor) {
    vec4 ret;
    ret.w = 1.0 - max(max(inColor.x, inColor.y), inColor.z);
    ret.x = (1.0-inColor.x-ret.w)/(1.0-ret.w);
    ret.y = (1.0-inColor.y-ret.w)/(1.0-ret.w);
    ret.z = (1.0-inColor.z-ret.w)/(1.0-ret.w);
    return ret;
}
void main() {
    const vec2 originOffsets[4] = vec2[4](vec2(-1.,0.),vec2(0.,1.),vec2(1.,0.),vec2(0.,-1.));
    vec4 plates = vec4(0.);
    int i;
    int j;
    for (i=0; i<4; ++i) {
        float angle = radians(13.+float(i)*23.);
        mat2 ccTrans = mat2(cos(angle),sin(angle),-sin(angle),cos(angle));
        mat2 back = mat2(cos(angle),-sin(angle),sin(angle),cos(angle));
        vec2 gridOriginLoc = floor(back * gl_FragCoord.xy / gridSize);
        vec2 gridDotLoc = vec2(gridOriginLoc.x*gridSize, gridOriginLoc.y*gridSize) + vec2(gridSize/2.0);
        vec2 renderDotLoc = ccTrans * gridDotLoc;
        vec4 renderDotImageColorRGB = IMG_PIXEL(inputImage, renderDotLoc);
        vec4 renderDotImageColorCMYK = RGBAtoCMYK(renderDotImageColorRGB);
        float imageChannelAmount = renderDotImageColorCMYK[i];
        float dotRadius = imageChannelAmount * (gridSize*1.50/2.0);
        float separation = distance(gl_FragCoord.xy,renderDotLoc);
        plates[i] += (dotRadius > 0.) ? 1.-smoothstep(dotRadius*.62,dotRadius,separation) : 0.;
        for (j=0; j<4; ++j) {
            gridDotLoc = vec2((gridOriginLoc.x+originOffsets[j].x)*gridSize,
                             (gridOriginLoc.y+originOffsets[j].y)*gridSize) + vec2(gridSize/2.0);
            renderDotLoc = ccTrans * gridDotLoc;
            renderDotImageColorRGB = IMG_PIXEL(inputImage, renderDotLoc);
            renderDotImageColorCMYK = RGBAtoCMYK(renderDotImageColorRGB);
            imageChannelAmount = renderDotImageColorCMYK[i];
            dotRadius = imageChannelAmount * (gridSize*1.50/2.0);
            separation = distance(gl_FragCoord.xy,renderDotLoc);
            plates[i] += (dotRadius > 0.) ? 1.-smoothstep(dotRadius*.62,dotRadius,separation) : 0.;
        }
    }
    vec3 paper = vec3(.98,.89,.72);
    vec3 ink = vec3(1.) - clamp(plates.rgb*.80,0.,.92);
    vec3 plate = IMG_THIS_PIXEL(inputImage).rgb;
    vec3 tinted = paper*ink*(1.-clamp(plates.w*.86,0.,.92));
    gl_FragColor = vec4(mix(tinted,plate,.28),1.);
}
