/*
{
  "ISFVSN": "2",
  "DESCRIPTION": "Diagonal shutter with a soft leading edge",
  "CREDIT": "FrameRudiments contributors",
  "CATEGORIES": [
    "Transition"
  ],
  "INPUTS": [
    {
      "NAME": "startImage",
      "TYPE": "image"
    },
    {
      "NAME": "endImage",
      "TYPE": "image"
    },
    {
      "NAME": "progress",
      "TYPE": "float",
      "MIN": 0,
      "MAX": 1
    },
    {
      "NAME": "softness",
      "TYPE": "float",
      "MIN": 0.005,
      "MAX": 0.15,
      "DEFAULT": 0.035
    }
  ]
}
*/
void main() {
    vec4 a = IMG_THIS_NORM_PIXEL(startImage);
    vec4 b = IMG_THIS_NORM_PIXEL(endImage);
    vec2 uv = isf_FragNormCoord;
    float diagonal = (uv.x + uv.y) * 0.5;
    float edge = mix(-softness, 1.0 + softness, progress);
    float amount = 1.0 - smoothstep(edge - softness, edge + softness, diagonal);
    if (progress <= 0.0) {
        gl_FragColor = a;
    } else if (progress >= 1.0) {
        gl_FragColor = b;
    } else {
        float alpha = mix(a.a, b.a, amount);
        vec3 colour = mix(a.rgb * a.a, b.rgb * b.a, amount) / max(alpha, 0.00001);
        gl_FragColor = vec4(colour, alpha);
    }
}
