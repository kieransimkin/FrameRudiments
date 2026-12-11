/*
{
  "ISFVSN": "2",
  "DESCRIPTION": "Alpha-weighted dissolve",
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
void main() {
    vec4 a = IMG_THIS_NORM_PIXEL(startImage);
    vec4 b = IMG_THIS_NORM_PIXEL(endImage);
    float amount = progress;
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
