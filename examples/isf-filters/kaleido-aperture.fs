/*{
  "ISFVSN":"2",
  "DESCRIPTION":"Morphs a photographic aperture from round to diamond to clover.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Filter","Geometry"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"fromShape","TYPE":"long","VALUES":[0,1,2],
     "LABELS":["Round","Diamond","Clover"],"DEFAULT":0},
    {"NAME":"toShape","TYPE":"long","VALUES":[0,1,2],
     "LABELS":["Round","Diamond","Clover"],"DEFAULT":2}
  ]
}*/
float aperture(vec2 p, int kind) {
    if (kind == 0)
        return length(p);
    else if (kind == 1)
        return .75 * (abs(p.x) + abs(p.y));
    else if (kind == 2)
        return length(p) - .15 * cos(4. * atan(p.y, p.x + .00001));
}

void main() {
    vec2 uv = isf_FragNormCoord;
    vec2 p = (uv - .5) * vec2(RENDERSIZE.x / RENDERSIZE.y, 1.);
    float blend = .5 - .5 * cos(TIME * 2.2);
    float a = aperture(p, fromShape);
    float b = aperture(p, toShape);
    float d = mix(a, b, blend);
    float open = 1. - smoothstep(.37, .40, d);
    float edge = exp(-105. * abs(d - .386));
    vec4 source = IMG_THIS_NORM_PIXEL(inputImage);
    vec3 violet = vec3(.056, .023, .087) + .30 * source.rgb;
    vec3 bright = min(source.rgb * 1.22 + vec3(.064, .10, .15), 1.);
    vec3 colour = mix(violet, bright, open) + edge * mix(vec3(.12, .68, .86), vec3(.82, .30, .12), blend);
    gl_FragColor = vec4(colour, source.a);
}
