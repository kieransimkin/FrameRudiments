/*{"ISFVSN":"2.0","DESCRIPTION":"A stereo FFT separates warm and cool edges of the input image.",
"CREDIT":"FrameRudiments contributors","INPUTS":[{"NAME":"inputImage","TYPE":"image"},
{"NAME":"bands","TYPE":"audioFFT","MAX":256},{"NAME":"width","TYPE":"float","DEFAULT":0.06,"MIN":0.0,"MAX":0.16}]}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    float left = IMG_NORM_PIXEL(bands, vec2(0.018, 0.25)).r;
    float right = IMG_NORM_PIXEL(bands, vec2(0.036, 0.75)).r;
    vec2 offset = vec2(width * (0.65 + 1.8 * sqrt(left)), width * (0.10 + sqrt(right)) * sin(TIME * 2.0));
    vec4 im = IMG_NORM_PIXEL(inputImage, uv);
    vec4 early = IMG_NORM_PIXEL(inputImage, uv - offset);
    vec4 late = IMG_NORM_PIXEL(inputImage, uv + offset);
    float ea = max(early.r, max(early.g, early.b));
    float eb = max(late.r, max(late.g, late.b));
    vec3 colour = im.rgb + 1.2 * ea * early.a * vec3(0.89, 0.13, 0.45);
    colour += 1.1 * eb * late.a * vec3(0.10, 0.56, 1.0);
    gl_FragColor = vec4(clamp(colour, 0.0, 1.0), max(im.a, max(early.a, late.a)));
}
