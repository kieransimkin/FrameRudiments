/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Six-tone posterisation blending an amber dockside print with a cool violet night grade.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Color Effect"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"motion","TYPE":"float","DEFAULT":1.0,"MIN":0.0,"MAX":1.0},
    {"NAME":"grade","TYPE":"float","DEFAULT":0.5,"MIN":0.0,"MAX":1.0}
  ]
}*/
const vec3 emberBlack = vec3(.035,.02,.045);
const vec3 emberPurple = vec3(.16,.04,.17);
const vec3 emberRed = vec3(.40,.085,.15);
const vec3 emberCoral = vec3(.72,.27,.26);
const vec3 emberGold = vec3(.95,.63,.30);
const vec3 emberWhite = vec3(1.,.9,.63);
const vec3 tideBlack = vec3(.014,.04,.10);
const vec3 tideBlue = vec3(.049,.13,.32);
const vec3 tidePurple = vec3(.19,.16,.51);
const vec3 tideTeal = vec3(.10,.61,.72);
const vec3 tideSky = vec3(.36,.81,.94);
const vec3 tideWhite = vec3(.88,.94,1.);
vec3 printTone(int palette, int level) {
    vec3 result = vec3(0.);
    if (palette == 0) {
        if (level == 0) result.rgb = emberBlack;
        else if (level == 1) result.rgb = emberPurple;
        else if (level == 2) result.rgb = emberRed;
        else if (level == 3) result.rgb = emberCoral;
        else if (level == 4) result.rgb = emberGold;
        else if (level == 5) result.rgb = emberWhite;
    } else if (palette == 1) {
        if (level == 0) result.rgb = tideBlack;
        else if (level == 1) result.rgb = tideBlue;
        else if (level == 2) result.rgb = tidePurple;
        else if (level == 3) result.rgb = tideTeal;
        else if (level == 4) result.rgb = tideSky;
        else if (level == 5) result.rgb = tideWhite;
    }
    return result;
}
void main() {
    vec4 source = IMG_THIS_NORM_PIXEL(inputImage);
    float luma = dot(source.rgb, vec3(.24,.65,.11));
    float position = 5. * pow(clamp(luma,0.,1.),.55);
    int level = int(clamp(floor(position+.15),0.,5.));
    float sweep = .5 + .5 * sin(TIME*2.2 + isf_FragNormCoord.y*1.7);
    vec3 colour = mix(printTone(0,level),printTone(1,level),mix(grade,sweep,motion));
    gl_FragColor = vec4(colour,source.a);
}
