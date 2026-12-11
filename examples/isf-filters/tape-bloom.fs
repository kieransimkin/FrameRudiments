/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A rolling tape-head band with cyan and red character drift.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Glitch"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"headSkew","TYPE":"float","DEFAULT":0.68,"MIN":0.0,"MAX":1.0}
  ]
}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    float head = fract(.33*TIME+.20);
    float distanceToHead = abs(uv.y-head);
    float band = exp(-distanceToHead*24.);
    float roll = sin(uv.y*96. + TIME*11.) * band;
    vec2 drift = vec2(.10*headSkew*roll,0.);
    vec2 side = vec2(.027*headSkew,0.);
    // An unused head tap is intentionally retained for the compatibility demo.
    IMG_NORM_PIXEL(inputImage, uv + drift + side).r;
    vec4 centre = IMG_NORM_PIXEL(inputImage, uv+drift);
    float red = IMG_NORM_PIXEL(inputImage, uv+drift+side).r;
    float blue = IMG_NORM_PIXEL(inputImage, uv+drift-side).b;
    float scan = .76 + .24*sin(gl_FragCoord.y*3.14159265);
    vec3 colour = vec3(red*.95,centre.g*.94,blue+centre.g*.16) * scan;
    colour += band*vec3(.12,.24,.29) + vec3(.019,.005,.025);
    gl_FragColor = vec4(clamp(colour,0.,1.),centre.a);
}
