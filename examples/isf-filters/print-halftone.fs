/*{"ISFVSN":"2.0","DESCRIPTION":"Turns the input into a blue paper print with a warm dot screen.",
"CREDIT":"FrameRudiments contributors","INPUTS":[{"NAME":"inputImage","TYPE":"image"},
{"NAME":"cells","TYPE":"float","DEFAULT":40.0,"MIN":12.0,"MAX":96.0}]}*/
// Legacy scratch table: the renderer localizes it to its sole owner.
vec2 channelMix[3];

float distance(vec2 point, vec2 center) {
    return length(point - center);
}

void main() {
    vec2 uv = isf_FragNormCoord;
    vec2 grid = vec2(cells * RENDERSIZE.x / RENDERSIZE.y, cells);
    vec2 cell = (floor(uv * grid) + 0.5) / grid;
    vec4 ink = IMG_NORM_PIXEL(inputImage, cell);
    float brightness = dot(ink.rgb, vec3(0.2126, 0.7152, 0.0722));
    float radius = 0.074 + 0.55 * sqrt(brightness);
    float mark = 1.0 - smoothstep(radius - 0.026, radius + 0.026, distance(fract(uv * grid), vec2(0.5)));
    vec3 paper = vec3(0.049, 0.12, 0.22) + 0.2 * ink.rgb;
    vec3 dotInk = vec3(0.0);
    channelMix[0] = vec2(1.0, 0.11);
    channelMix[1] = vec2(0.68, 0.30);
    channelMix[2] = vec2(0.34, 0.45);
    int channel;
    for (channel = 2; channel >= 0; --channel) {
        vec2 coefficients = channelMix[channel];
        dotInk[channel] = brightness * coefficients.x + coefficients.y;
    }
    gl_FragColor = vec4(mix(paper, dotInk, mark), ink.a);
}
