/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Copper highlights and a cold vignette drawn on a floating-point final plate.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Color Effect"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"exposure","TYPE":"float","DEFAULT":1.45,"MIN":0.0,"MAX":2.5}
  ],
  "PASSES":[{"FLOAT":true,"DESCRIPTION":"Float plate before RGBA8 composition"}]
}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    vec2 position = uv - vec2(.52,.45);
    vec4 image = IMG_NORM_PIXEL(inputImage, uv);
    float radius = length(position);
    float ray = .5 + .5*cos(29.*radius-TIME*4.5+position.y*3.5);
    float edge = smoothstep(.18,.7,radius);
    float brightness = dot(image.rgb,vec3(.25,.6,.15));
    float copper = (pow(ray,5.)*.78 + .9*brightness) * (1.-.68*edge) * exposure;
    vec3 ink = image.rgb*vec3(.98,.68,.58) + copper*vec3(1.18,.48,.12) - edge*vec3(.10,.10,.04);
    gl_FragColor = vec4(ink,image.a);
}
