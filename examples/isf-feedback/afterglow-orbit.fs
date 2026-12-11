/*{
 "ISFVSN":"2.0","DESCRIPTION":"Audio-lit orbital embers leave a persistent blue and amber wake.",
 "CREDIT":"FrameRudiments contributors","CATEGORIES":["Audio Visualizer","Feedback"],
 "INPUTS":[{"NAME":"bands","TYPE":"audioFFT","MAX":256},
           {"NAME":"memory","TYPE":"float","MIN":0.0,"MAX":0.985,"DEFAULT":0.935}],
 "PASSES":[{"TARGET":"inkTrail","PERSISTENT":true,"FLOAT":true,"WIDTH":"$WIDTH/2","HEIGHT":"$HEIGHT/2"},{}]
}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    vec2 p = (uv - vec2(0.5)) * vec2(RENDERSIZE.x / RENDERSIZE.y, 1.0);
    vec2 orbit = vec2(0.27 * cos(TIME * 3.4), 0.26 * sin(TIME * 2.15));
    vec2 twin = vec2(-0.26 * sin(TIME * 2.5), -0.20 * cos(TIME * 3.0));
    float low = IMG_NORM_PIXEL(bands, vec2(0.016, 0.25)).r;
    float high = IMG_NORM_PIXEL(bands, vec2(0.12, 0.75)).r;
    vec3 old = IMG_NORM_PIXEL(inkTrail, (uv - vec2(0.5)) * 1.009 + vec2(0.5, 0.502)).rgb;
    vec3 current = IMG_NORM_PIXEL(inkTrail, uv).rgb;
    float spot = exp(-length(p - orbit) * 29.0) * (0.45 + 3.3 * sqrt(low));
    float peer = exp(-length(p - twin) * 30.0) * (0.25 + 4.0 * sqrt(high));
    vec3 fresh = spot * vec3(0.14, 0.83, 1.0) + peer * vec3(1.0, 0.46, 0.22);
    vec3 history = max(old * memory, fresh);
    vec3 view = vec3(0.025, 0.045, 0.09) + current;
    gl_FragColor = PASSINDEX == 0 ? vec4(history, 1.0) : vec4(clamp(view, 0.0, 1.0), 1.0);
}
