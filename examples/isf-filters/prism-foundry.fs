/*{
  "ISFVSN": "2",
  "DESCRIPTION": "Five travelling foil ribbons, each with four independent controls.",
  "CREDIT": "FrameRudiments contributors",
  "CATEGORIES": [
    "Filter",
    "Color Effect"
  ],
  "INPUTS": [
    {
      "NAME": "inputImage",
      "TYPE": "image"
    },
    {
      "NAME": "rubyInk",
      "TYPE": "color",
      "DEFAULT": [
        0.91,
        0.15,
        0.27,
        1.0
      ]
    },
    {
      "NAME": "rubyScale",
      "TYPE": "float",
      "MIN": 0.25,
      "MAX": 3.0,
      "DEFAULT": 1.6
    },
    {
      "NAME": "rubyPhase",
      "TYPE": "float",
      "MIN": 0.0,
      "MAX": 1.0,
      "DEFAULT": 0.06
    },
    {
      "NAME": "rubyGain",
      "TYPE": "float",
      "MIN": 0.0,
      "MAX": 1.0,
      "DEFAULT": 0.56
    },
    {
      "NAME": "goldInk",
      "TYPE": "color",
      "DEFAULT": [
        0.99,
        0.66,
        0.19,
        1.0
      ]
    },
    {
      "NAME": "goldScale",
      "TYPE": "float",
      "MIN": 0.25,
      "MAX": 3.0,
      "DEFAULT": 1.2
    },
    {
      "NAME": "goldPhase",
      "TYPE": "float",
      "MIN": 0.0,
      "MAX": 1.0,
      "DEFAULT": 0.22
    },
    {
      "NAME": "goldGain",
      "TYPE": "float",
      "MIN": 0.0,
      "MAX": 1.0,
      "DEFAULT": 0.66
    },
    {
      "NAME": "jadeInk",
      "TYPE": "color",
      "DEFAULT": [
        0.06,
        0.69,
        0.52,
        1.0
      ]
    },
    {
      "NAME": "jadeScale",
      "TYPE": "float",
      "MIN": 0.25,
      "MAX": 3.0,
      "DEFAULT": 0.93
    },
    {
      "NAME": "jadePhase",
      "TYPE": "float",
      "MIN": 0.0,
      "MAX": 1.0,
      "DEFAULT": 0.39
    },
    {
      "NAME": "jadeGain",
      "TYPE": "float",
      "MIN": 0.0,
      "MAX": 1.0,
      "DEFAULT": 0.71
    },
    {
      "NAME": "aquaInk",
      "TYPE": "color",
      "DEFAULT": [
        0.11,
        0.75,
        0.97,
        1.0
      ]
    },
    {
      "NAME": "aquaScale",
      "TYPE": "float",
      "MIN": 0.25,
      "MAX": 3.0,
      "DEFAULT": 1.37
    },
    {
      "NAME": "aquaPhase",
      "TYPE": "float",
      "MIN": 0.0,
      "MAX": 1.0,
      "DEFAULT": 0.61
    },
    {
      "NAME": "aquaGain",
      "TYPE": "float",
      "MIN": 0.0,
      "MAX": 1.0,
      "DEFAULT": 0.78
    },
    {
      "NAME": "violetInk",
      "TYPE": "color",
      "DEFAULT": [
        0.58,
        0.2,
        0.84,
        1.0
      ]
    },
    {
      "NAME": "violetScale",
      "TYPE": "float",
      "MIN": 0.25,
      "MAX": 3.0,
      "DEFAULT": 1.17
    },
    {
      "NAME": "violetPhase",
      "TYPE": "float",
      "MIN": 0.0,
      "MAX": 1.0,
      "DEFAULT": 0.84
    },
    {
      "NAME": "violetGain",
      "TYPE": "float",
      "MIN": 0.0,
      "MAX": 1.0,
      "DEFAULT": 0.57
    }
  ]
}*/

vec3 lay(vec4 ink, float frequency, float phase, float gain, vec2 uv, float luma) {
    float x = fract(uv.x*frequency + uv.y*.28 + phase + .18*sin(TIME*2.6 + phase*6.2831853));
    float window = max(1.-abs(x-.5)*4.8,0.);
    float shine = pow(window,2.2) * (.2+.8*sin(uv.y*12. + phase*3.14159265)*sin(uv.y*12. + phase*3.14159265));
    return ink.rgb * ink.a * gain * window * (.24 + luma*1.8) + shine*.075*ink.rgb;
}
void main() {
    vec2 uv = isf_FragNormCoord;
    vec4 plate = IMG_NORM_PIXEL(inputImage,uv);
    float luma = dot(plate.rgb,vec3(.24,.62,.14));
    vec3 foil = vec3(.018,.022,.04);
    foil += lay(rubyInk, rubyScale, rubyPhase, rubyGain, uv, luma);
    foil += lay(goldInk, goldScale, goldPhase, goldGain, uv, luma);
    foil += lay(jadeInk, jadeScale, jadePhase, jadeGain, uv, luma);
    foil += lay(aquaInk, aquaScale, aquaPhase, aquaGain, uv, luma);
    foil += lay(violetInk, violetScale, violetPhase, violetGain, uv, luma);
    gl_FragColor = vec4(clamp(foil + plate.rgb*.49,0.,1.),plate.a);
}
