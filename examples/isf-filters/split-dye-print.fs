/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Three photographic dye treatments selected by a closed set of print stocks.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Color Effect"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"stock","TYPE":"long","VALUES":[-2,1,4],
     "LABELS":["Copper cyan","Violet gold","Silver ink"],"DEFAULT":-2},
    {"NAME":"amount","TYPE":"float","MIN":0.0,"MAX":1.0,"DEFAULT":0.9}
  ]
}*/
void main() {
    vec4 source = IMG_THIS_NORM_PIXEL(inputImage);
    float y = dot(source.rgb, vec3(.2126, .7152, .0722));
    float toe = smoothstep(.05, .72, y);
    float shoulder = smoothstep(.42, 1., y);
    vec3 ink;
    if (stock == -2) {
        ink = mix(vec3(.026, .14, .20), vec3(.07, .78, .80), toe);
        ink = mix(ink, vec3(1., .53, .23), shoulder);
    } else if (1 == stock) {
        ink = mix(vec3(.11, .037, .23), vec3(.60, .33, .95), toe);
        ink = mix(ink, vec3(1., .83, .38), shoulder);
    } else if (stock == 4) {
        ink = mix(vec3(.021, .035, .058), vec3(.77, .86, .95), toe);
        ink = mix(ink, vec3(.99, .98, .91), shoulder);
    }
    gl_FragColor = vec4(mix(source.rgb, ink, amount), source.a);
}
