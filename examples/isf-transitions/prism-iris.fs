/*
{
  "ISFVSN": "2",
  "DESCRIPTION": "Six-sided iris with a chromatic rim",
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
    }
  ]
}
*/
#define HEX_SLOPE 0.866

float hexRadius(vec2 uv) {
    return max(abs(uv.y), abs(uv.x) * HEX_SLOPE + abs(uv.y) * 0.5);
}

vec3 addRim(vec3 colour, float amount) {
    if (amount <= 0.0 || amount >= 1.0) return colour;
    highp float rim = 4.0 * amount * (1.0 - amount) * sin(progress * 3.14159);
    return mix(colour, vec3(0.32, 0.95, 1.0), rim * 0.65);
}

void main() {
    vec4 a = IMG_THIS_NORM_PIXEL(startImage);
    vec4 b = IMG_THIS_NORM_PIXEL(endImage);
    vec2 uv = isf_FragNormCoord - vec2(0.5);
    float distance = hexRadius(uv);
    float edge = mix(-0.03, 0.73, progress);
    float amount = 1.0 - smoothstep(edge - 0.018, edge + 0.018, distance);
    if (progress <= 0.0) {
        gl_FragColor = a;
    } else if (progress >= 1.0) {
        gl_FragColor = b;
    } else {
        float alpha = mix(a.a, b.a, amount);
        vec3 colour = mix(a.rgb * a.a, b.rgb * b.a, amount) / max(alpha, 0.00001);
        gl_FragColor = vec4(addRim(colour, amount), alpha);
    };
}
