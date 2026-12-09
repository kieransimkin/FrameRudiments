/*{"ISFVSN":"2.0","DESCRIPTION":"Uses an explicitly pinned still as an animated ink texture.",
"CREDIT":"FrameRudiments contributors",
"IMPORTED":{"inkTexture":{"PATH":"textures/ink-pattern.png"}},
"INPUTS":[{"NAME":"inputImage","TYPE":"image"}]}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    vec4 plate = IMG_NORM_PIXEL(inputImage, uv);
    vec2 patternUV = fract(uv * 1.5 + vec2(TIME * 0.07, -TIME * 0.03));
    vec3 ink = IMG_NORM_PIXEL(inkTexture, patternUV).rgb;
    float luma = dot(plate.rgb, vec3(0.2126, 0.7152, 0.0722));
    vec3 out_color = mix(plate.rgb * 0.40, ink, smoothstep(0.06, 0.65, luma));
    gl_FragColor.rgb = out_color;
    gl_FragColor.a = plate.a;
}
