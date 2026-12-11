/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A moving ordered screen prints cyan and rose inks on dark paper.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Halftone Effect"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"grain","TYPE":"float","DEFAULT":2.0,"MIN":1.0,"MAX":6.0}
  ]
}*/
float density(vec3 colour) {
    return dot(colour,vec3(.31,.48,.21));
}
float density(vec4 colour) {
    return dot(colour.rgb,vec3(.16,.26,.58)) * colour.a;
}
float press(vec2 position, float level) {
    vec2 cell = mod(floor(position),vec2(2.));
    float threshold = (cell.x == 0.) ? .10 + .51 * cell.y : .80 - .47 * cell.y;
    return step(threshold, level);
}
vec3 press(vec2 position, vec3 colour) {
    return colour * press(position,density(colour));
}
vec4 press(vec2 position, vec4 colour) {
    return vec4(colour.rgb * press(position,density(colour)),1.0);
}
void main() {
    vec4 source = IMG_THIS_NORM_PIXEL(inputImage);
    vec2 grid = gl_FragCoord.xy/grain;
    vec3 screenTone = pow(clamp(source.rgb,0.,1.),vec3(.43));
    vec3 cyan = press(grid,screenTone);
    vec4 warm = press(grid + vec2(floor(TIME*6.),1.),vec4(screenTone.bgr,source.a));
    vec3 print = vec3(.024,.022,.058) + cyan.x*vec3(.11,.58,.63) + warm.x*vec3(.48,.10,.25);
    print += .3 * screenTone;
    gl_FragColor = vec4(clamp(print,0.,1.),source.a);
}
