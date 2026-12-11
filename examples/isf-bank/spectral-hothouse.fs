/*{"ISFVSN":"2.0","DESCRIPTION":"Frequency bands grow into a shoreline of cool glass reeds and heated tips.",
"CREDIT":"FrameRudiments contributors","INPUTS":[{"NAME":"bands","TYPE":"audioFFT","MAX":256}]}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    float a = floor(uv.x * 24.0) / 24.0;
    float band = IMG_NORM_PIXEL(bands, vec2(0.009 + 0.28 * a * a, 0.25)).r;
    float peak = IMG_NORM_PIXEL(bands, vec2(0.009 + 0.28 * a * a, 0.75)).r;
    float top = 0.11 + 0.6 * sqrt(band);
    float cell = abs(fract(uv.x * 24.0) - 0.5);
    vec3 outInk = vec3(0.023, 0.08, 0.105);
    if (uv.y < top && cell < 0.41) {
        float luma = 0.18 + 0.84 * uv.y / top;
        outInk = luma * mix(vec3(0.074, 0.66, 0.35), vec3(0.97, 0.7, 0.25), clamp(4.4 * peak, 0.0, 1.0));
    } else if (uv.y < top + 0.045 + peak && cell < 0.38) {
        outInk += vec3(0.92, 0.45, 0.23) * (0.12 + 1.4 * peak);
    } else {
        outInk += vec3(0.08, 0.08, 0.19) * exp(-2.4 * uv.y);
    }
    gl_FragColor = vec4(outInk, 1.0);
}
