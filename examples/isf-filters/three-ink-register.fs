/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Three ink plates drift apart across the frame, then snap back into register.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Color Effect"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"spread","TYPE":"float","DEFAULT":0.035,"MIN":0.0,"MAX":0.1}
  ]
}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    vec4 centre = IMG_NORM_PIXEL(inputImage, uv);
    float drift = spread * pow(.5 + .5*sin(TIME*4.4 + uv.y*2.5), 2.);
    float rose;
    float gold;
    float cobalt;
    for (int plate=0; plate<3; ++plate) {
        vec2 offset;
        if (plate==0) offset = vec2(1.,.18);
        else if (plate==1) offset = vec2(-.85,.44);
        else if (plate==2) offset = vec2(.05,-.8);
        vec3 sampled = IMG_NORM_PIXEL(inputImage, clamp(uv + drift*offset,vec2(0.),vec2(1.))).rgb;
        float ink;
        if (plate==0) {
            ink = max(sampled.r - .52*sampled.b,0.);
            rose = smoothstep(.065,.6,ink);
        } else if (plate==1) {
            ink = dot(sampled,vec3(.27,.61,.12));
            gold = smoothstep(.31,.85,ink);
        } else if (plate==2) {
            ink = max(sampled.b - .45*sampled.r,0.);
            cobalt = smoothstep(.06,.66,ink);
        }
    }
    vec3 paper = vec3(.028,.045,.08);
    vec3 print = paper + rose*vec3(.77,.1,.26) + gold*vec3(.87,.58,.19) + cobalt*vec3(.015,.49,.87);
    gl_FragColor = vec4(clamp(print,0.,1.),centre.a);
}
