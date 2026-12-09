/*{"ISFVSN":"2.0","DESCRIPTION":"Five differently coloured waveform curtains split and fall like refracted glass.",
"CREDIT":"FrameRudiments contributors","INPUTS":[{"NAME":"wave","TYPE":"audio","MAX":384}]}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    vec3 color = vec3(0.045, 0.029, 0.11);
    for (int i = 0; i < 5; ++i) {
        float level = float(i) * 0.22 + 0.06;
        float u = clamp(uv.x + sin(TIME * 0.9 + level) * 0.03, 0.0, 1.0);
        float wide = IMG_NORM_PIXEL(wave, vec2(u, (i < 3 ? 0.25 : 0.75))).r - 0.5;
        float waveY = level - 0.12 * sin(uv.x * 6.1 + TIME + level * 5.1) + 0.37 * wide;
        float dist = uv.y - waveY;
        if (dist < 0.0) {
            color += vec3(0.18, 0.39, 0.75) * exp(dist * 20.0) * (0.63 + level);
        } else {
            color += vec3(1.0, 0.27, 0.73) * exp(-dist * 76.0) * 0.44;
        }
    }
    gl_FragColor = vec4(clamp(color, 0.0, 1.0), 1.0);
}
