/*{"ISFVSN":"2.0","DESCRIPTION":"Twelve beads trace a listening orbit, mixing bright low notes and stereo waveform.",
"CREDIT":"FrameRudiments contributors","INPUTS":[{"NAME":"spec","TYPE":"audioFFT","MAX":256},{"NAME":"wave","TYPE":"audio","MAX":192}]}*/
void main() {
    vec2 p = (isf_FragNormCoord - vec2(0.5)) * vec2(RENDERSIZE.x / RENDERSIZE.y, 1.0);
    vec3 outInk = vec3(0.02, 0.039, 0.084);
    for (int i = 0; i < 12; i++) {
        float u = float(i) / 12.0;
        float phase = u * 6.2831853 + TIME * 0.54;
        float strength = IMG_NORM_PIXEL(spec, vec2(0.005 + 0.17 * u * u, 0.25)).r;
        float stroke = IMG_NORM_PIXEL(wave, vec2(u, 0.75)).r - 0.5;
        vec2 bead = vec2(cos(phase), sin(phase)) * (0.24 + 0.13 * stroke);
        float glow = exp(-length(p - bead) * 28.0) * (0.23 + 2.8 * strength);
        outInk += glow * mix(vec3(0.12, 0.68, 0.97), vec3(1.0, 0.36, 0.31), u);
    }
    gl_FragColor = vec4(clamp(outInk, 0.0, 1.0), 1.0);
}
