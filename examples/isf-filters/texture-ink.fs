/*{"ISFVSN":"2.0","DESCRIPTION":"Uses an explicitly pinned still as an animated ink texture.",
"CREDIT":"FrameRudiments contributors",
"IMPORTED":{"inkTexture":{"PATH":"textures/ink-pattern.png"}},
"INPUTS":[{"NAME":"inputImage","TYPE":"image"}]}*/
vec2 wrap_ink(vec2);

vec2 inkScroll = vec2(TIME * 0.07, -TIME * 0.03);

vec2 ink_coordinates(in vec2 uv) {
    vec2 mapped;
    {
        mat2 basis = mat2(1.5);
        mapped = basis * uv + inkScroll;
    }
    return wrap_ink(mapped);
}

const vec3 luminance = vec3(0.2126, 0.7152, 0.0722);

void main() {
    vec2 uv = isf_FragNormCoord;
    vec4 plate = IMG_NORM_PIXEL(inputImage, uv);
    vec2 patternUV = ink_coordinates(uv);
    vec3 ink = IMG_NORM_PIXEL(inkTexture, patternUV).rgb;
    float luma = dot(plate.rgb, luminance);
    vec3 out_color = mix(plate.rgb * 0.40, ink, smoothstep(0.06, 0.65, luma));
    gl_FragColor.rgb = out_color;
    gl_FragColor.a = plate.a;
}

vec2 wrap_ink(vec2 uv) {
    return fract(uv);
}
