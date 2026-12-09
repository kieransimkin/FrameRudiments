/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Staggered glass cells flash gold and fill with the next image.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Transition","Tiles"],
  "INPUTS":[
    {"NAME":"startImage","TYPE":"image"},
    {"NAME":"endImage","TYPE":"image"},
    {"NAME":"progress","TYPE":"float","DEFAULT":0.0,"MIN":0.0,"MAX":1.0}
  ]
}*/
struct GlassCell {
    float horizontal;
    float vertical;
    float delay;
    float rim;
};
GlassCell cellAt(vec2 point) {
    vec2 side = vec2(1.,1.7320508);
    vec2 first = mod(point,side) - side*.5;
    vec2 second = mod(point+side*.5,side) - side*.5;
    vec2 local = dot(first,first) < dot(second,second) ? first : second;
    vec2 centre = point - local;
    GlassCell cell;
    cell.horizontal = local.x;
    cell.vertical = local.y;
    cell.delay = clamp(.04*centre.x + .04*centre.y,0.,.68);
    vec2 distanceToEdge = abs(local);
    float hexDistance = max(distanceToEdge.x, dot(distanceToEdge,vec2(.5,.8660254)));
    cell.rim = smoothstep(.40,.49,hexDistance);
    return cell;
}
void main() {
    vec2 uv = isf_FragNormCoord;
    if (progress <= 0.) {
        gl_FragColor = IMG_NORM_PIXEL(startImage, uv);
    } else if (progress >= 1.) {
        gl_FragColor = IMG_NORM_PIXEL(endImage, uv);
    } else {
        GlassCell cell = cellAt(uv*13.);
        float turn = smoothstep(cell.delay,cell.delay+.32,progress);
        float flash = sin(turn*3.14159265);
        vec2 offset = vec2(cell.horizontal,cell.vertical)*.065*flash;
        vec4 src = IMG_NORM_PIXEL(startImage,clamp(uv-offset,0.,1.));
        vec4 dst = IMG_NORM_PIXEL(endImage,clamp(uv+offset,0.,1.));
        vec4 colour = mix(src,dst,smoothstep(.3,.7,turn));
        colour.rgb += vec3(.62,.38,.11) * flash * cell.rim;
        gl_FragColor = vec4(clamp(colour.rgb,0.,1.),colour.a);
    }
}
