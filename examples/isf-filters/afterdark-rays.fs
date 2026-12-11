/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Magenta and gold rays radiate from a moving vanishing point.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Glow"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"shine","TYPE":"float","DEFAULT":1.3,"MIN":0.0,"MAX":2.0}
  ]
}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    vec2 lamp = vec2(.5+.21*sin(TIME*1.1),.52+.11*cos(TIME*1.8));
    vec4 plate = IMG_NORM_PIXEL(inputImage,uv);
    vec2 cursor = uv;
    vec2 stride = (uv-lamp)*.038;
    vec3 haze = vec3(0.);
    float decay = 1.0;
    int rays = 24;
    for (int i=0;i<rays;++i) {
        cursor -= stride;
        vec3 tap = IMG_NORM_PIXEL(inputImage,cursor).rgb;
        float light = dot(tap,vec3(.25,.5,.25));
        haze += pow(light,2.) * decay * mix(vec3(.58,.11,.38),vec3(1.,.58,.20),cursor.y);
        decay *= .965;
    }
    vec3 result = plate.rgb*vec3(.53,.41,.52) + haze * shine / 3.5;
    gl_FragColor = vec4(clamp(result,0.,1.),plate.a);
}
