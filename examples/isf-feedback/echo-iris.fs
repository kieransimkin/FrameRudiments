/*{
 "ISFVSN":"2.0","DESCRIPTION":"A spectral iris blooms into repeated echoes and drifting turquoise rings.",
 "CREDIT":"FrameRudiments contributors","CATEGORIES":["Audio Visualizer","Feedback"],
 "INPUTS":[{"NAME":"wave","TYPE":"audio","MAX":256},
           {"NAME":"decay","TYPE":"float","MIN":0.0,"MAX":0.975,"DEFAULT":0.92}],
 "PASSES":[{"TARGET":"irisStore","PERSISTENT":true,"WIDTH":"$WIDTH/2","HEIGHT":"$HEIGHT/2"}]
}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    vec2 p = uv - vec2(0.5);
    p = vec2(p.x * RENDERSIZE.x / RENDERSIZE.y, p.y);
    float a = atan(p.y, p.x + 0.00001);
    float r = length(p);
    float signal = abs(IMG_NORM_PIXEL(wave, vec2(0.5 + 0.5 * cos(a * 2.0 + TIME), 0.25)).r - 0.5);
    float iris = 0.16 + 0.059 * cos(4.0 * a - TIME * 2.3) + 0.14 * signal;
    float line = exp(-abs(r - iris) * 125.0) * (0.48 + 3.1 * signal);
    vec3 old = IMG_NORM_PIXEL(irisStore, (uv - vec2(0.5)) * 0.957 + vec2(0.5)).rgb;
    vec3 pigment = line * mix(vec3(0.15, 0.71, 0.9), vec3(0.81, 0.28, 0.82), 0.5 + 0.5 * sin(a + TIME));
    vec3 colour = max(old * decay, pigment + vec3(0.01, 0.027, 0.06));
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), 1.0);
}
