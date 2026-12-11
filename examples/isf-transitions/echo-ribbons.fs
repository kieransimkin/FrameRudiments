/*
{
  "ISFVSN": "2",
  "DESCRIPTION": "Ribbon reveal with persistent, fading misregistration",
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
  ],
  "PASSES": [
    {
      "TARGET": "ribbonHistory",
      "PERSISTENT": true,
      "FLOAT": true,
      "WIDTH": "$WIDTH/2",
      "HEIGHT": "$HEIGHT/2"
    },
    {}
  ]
}
*/
void main() {
    vec4 a = IMG_THIS_NORM_PIXEL(startImage);
    vec4 b = IMG_THIS_NORM_PIXEL(endImage);
    vec2 uv = isf_FragNormCoord;
    float lane = floor(uv.y * 12.0);
    float phase = fract(lane * 0.61803);
    float edge = mix(-0.25, 1.25, progress);
    float amount = 1.0 - smoothstep(edge - 0.06, edge + 0.06, uv.x + phase * 0.18);
    if (PASSINDEX == 1) {
        vec2 drift = vec2((phase - 0.5) * 0.032, -0.016);
        float old = IMG_NORM_PIXEL(ribbonHistory, uv + drift).r;
        amount = old;
    }
    if (PASSINDEX == 0) {
        float previous = IMG_THIS_NORM_PIXEL(ribbonHistory).r;
        gl_FragColor = vec4(mix(amount, previous, 0.88), 0.0, 0.0, 1.0);
    } else if (progress <= 0.0) {
        gl_FragColor = a;
    } else if (progress >= 1.0) {
        gl_FragColor = b;
    } else {
        float alpha = mix(a.a, b.a, amount);
        vec3 colour = mix(a.rgb * a.a, b.rgb * b.a, amount) / max(alpha, 0.00001);
        gl_FragColor = vec4(colour, alpha);
    }
}
