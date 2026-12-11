/*{"ISFVSN":"2.0","DESCRIPTION":"Accumulates highlights from the pinned footage and prints their fading ghosts.",
"CREDIT":"FrameRudiments contributors","INPUTS":[{"NAME":"inputImage","TYPE":"image"},
{"NAME":"memory","TYPE":"float","DEFAULT":0.94,"MIN":0.0,"MAX":0.985}],
"PASSES":[{"TARGET":"highlights","PERSISTENT":true,"FLOAT":true,"WIDTH":"$WIDTH/2","HEIGHT":"$HEIGHT/2"},{}]}*/
void main() {
    vec4 result;
    vec2 uv = gl_FragCoord.xy / RENDERSIZE;
    vec4 im = IMG_THIS_NORM_PIXEL(inputImage);
    if (PASSINDEX == 0) {
        vec2 drift = (uv - vec2(0.5)) * 1.004 + vec2(0.500, 0.502);
        vec3 previous = IMG_NORM_PIXEL(highlights, drift).rgb;
        vec3 live = smoothstep(vec3(0.28), vec3(0.88), im.rgb) * im.a;
        vec3 sparks = max(previous * memory, live);
        result = vec4(sparks, max(im.a, length(sparks) * 0.4));
    } else {
        vec4 echo = IMG_THIS_NORM_PIXEL(highlights);
        vec3 hue = vec3(0.31, 0.64, 1.0) * echo.g + vec3(0.95, 0.23, 0.45) * echo.r;
        result = vec4(clamp(im.rgb * 0.7 + hue, 0.0, 1.0), max(im.a, echo.a));
    }
    gl_FragColor = result;
}
