/*
{
  "ISFVSN": "2.0",
  "DESCRIPTION": "Eight fading echoes from a ten-pass history graph.",
  "CREDIT": "FrameRudiments contributors",
  "INPUTS": [
    {
      "NAME": "inputImage",
      "TYPE": "image"
    },
    {
      "NAME": "resetPrism",
      "TYPE": "event",
      "LABEL": "Restart tint pulse"
    }
  ],
  "PASSES": [
    {
      "TARGET": "pulse",
      "PERSISTENT": true,
      "FLOAT": true,
      "WIDTH": "1.0",
      "HEIGHT": "1",
      "DESCRIPTION": "One-pixel pulse state"
    },
    {
      "TARGET": "lag8",
      "PERSISTENT": true,
      "WIDTH": "floor($WIDTH/3.0)",
      "HEIGHT": "max($HEIGHT/3.0, 1.0)",
      "DESCRIPTION": "History image 8"
    },
    {
      "TARGET": "lag7",
      "PERSISTENT": true,
      "WIDTH": "floor($WIDTH/3.0)",
      "HEIGHT": "max($HEIGHT/3.0, 1.0)",
      "DESCRIPTION": "History image 7"
    },
    {
      "TARGET": "lag6",
      "PERSISTENT": true,
      "WIDTH": "floor($WIDTH/3.0)",
      "HEIGHT": "max($HEIGHT/3.0, 1.0)",
      "DESCRIPTION": "History image 6"
    },
    {
      "TARGET": "lag5",
      "PERSISTENT": true,
      "WIDTH": "floor($WIDTH/3.0)",
      "HEIGHT": "max($HEIGHT/3.0, 1.0)",
      "DESCRIPTION": "History image 5"
    },
    {
      "TARGET": "lag4",
      "PERSISTENT": true,
      "WIDTH": "floor($WIDTH/3.0)",
      "HEIGHT": "max($HEIGHT/3.0, 1.0)",
      "DESCRIPTION": "History image 4"
    },
    {
      "TARGET": "lag3",
      "PERSISTENT": true,
      "WIDTH": "floor($WIDTH/3.0)",
      "HEIGHT": "max($HEIGHT/3.0, 1.0)",
      "DESCRIPTION": "History image 3"
    },
    {
      "TARGET": "lag2",
      "PERSISTENT": true,
      "WIDTH": "floor($WIDTH/3.0)",
      "HEIGHT": "max($HEIGHT/3.0, 1.0)",
      "DESCRIPTION": "History image 2"
    },
    {
      "TARGET": "lag1",
      "PERSISTENT": true,
      "WIDTH": "floor($WIDTH/3.0)",
      "HEIGHT": "max($HEIGHT/3.0, 1.0)",
      "DESCRIPTION": "History image 1"
    },
    {
      "DESCRIPTION": "Present the full-resolution plate with the eight history images"
    }
  ]
}
*/
void main() {
    vec2 uv = isf_FragNormCoord;
    if (PASSINDEX == 0) {
        float phase = IMG_NORM_PIXEL(pulse, vec2(0.5)).r;
        gl_FragColor = vec4(resetPrism ? 0.0 : fract(phase + 0.017), 0.0, 0.0, 1.0);
    }
    else if (PASSINDEX == 1) { gl_FragColor = IMG_NORM_PIXEL(lag7, uv); }
    else if (PASSINDEX == 2) { gl_FragColor = IMG_NORM_PIXEL(lag6, uv); }
    else if (PASSINDEX == 3) { gl_FragColor = IMG_NORM_PIXEL(lag5, uv); }
    else if (PASSINDEX == 4) { gl_FragColor = IMG_NORM_PIXEL(lag4, uv); }
    else if (PASSINDEX == 5) { gl_FragColor = IMG_NORM_PIXEL(lag3, uv); }
    else if (PASSINDEX == 6) { gl_FragColor = IMG_NORM_PIXEL(lag2, uv); }
    else if (PASSINDEX == 7) { gl_FragColor = IMG_NORM_PIXEL(lag1, uv); }
    else if (PASSINDEX == 8) { gl_FragColor = IMG_NORM_PIXEL(inputImage, uv); }
    else if (PASSINDEX == 9) {
        vec3 base = IMG_NORM_PIXEL(inputImage, uv).rgb;
        float phase = IMG_NORM_PIXEL(pulse, vec2(0.5)).r;
        vec3 warm = vec3(1.0, 0.32, 0.28);
        vec3 cool = vec3(0.23, 0.67, 1.0);
        vec3 echoes = vec3(0.0);
        echoes += max(IMG_NORM_PIXEL(lag2, uv).rgb - base, vec3(0.0)) * 0.31;
        echoes += max(IMG_NORM_PIXEL(lag3, uv).rgb - base, vec3(0.0)) * 0.28;
        echoes += max(IMG_NORM_PIXEL(lag4, uv).rgb - base, vec3(0.0)) * 0.25;
        echoes += max(IMG_NORM_PIXEL(lag5, uv).rgb - base, vec3(0.0)) * 0.22;
        echoes += max(IMG_NORM_PIXEL(lag6, uv).rgb - base, vec3(0.0)) * 0.19;
        echoes += max(IMG_NORM_PIXEL(lag7, uv).rgb - base, vec3(0.0)) * 0.16;
        echoes += max(IMG_NORM_PIXEL(lag8, uv).rgb - base, vec3(0.0)) * 0.13;
        vec3 tint = mix(warm, cool, 0.5 + 0.5 * sin(phase * 6.283185));
        gl_FragColor = vec4(clamp(base * 0.9 + echoes * tint, 0.0, 1.0), 1.0);
    }
}
