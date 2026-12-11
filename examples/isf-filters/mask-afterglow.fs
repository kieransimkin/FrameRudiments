/*{"ISFVSN":"2.0","DESCRIPTION":"A separately timed mask reveals warm colour and leaves a persistent trail.",
"CREDIT":"FrameRudiments contributors",
"INPUTS":[{"NAME":"inputImage","TYPE":"image"},{"NAME":"maskImage","TYPE":"image"},
          {"NAME":"historyScale","TYPE":"float","MIN":0.125,"MAX":0.5,"DEFAULT":0.5}],
"PASSES":[{"TARGET":"maskHistory","PERSISTENT":true,"FLOAT":true,"WIDTH":"$WIDTH*$historyScale","HEIGHT":"$HEIGHT*$historyScale"},{}]}*/
void main() {
    vec2 uv = isf_FragNormCoord;
    vec4 maskRect = _maskImage_imgRect;
    float mask = IMG_PIXEL(maskImage, maskRect.xy + uv * maskRect.zw).r;
    if (PASSINDEX == 0) {
        vec2 drift = uv + vec2(-0.002, -0.004);
        vec4 maskHistory = IMG_NORM_PIXEL(maskHistory, drift);
        float older = maskHistory.r;
        gl_FragColor = vec4(max(mask, older * 0.948), mask, 0.0, 1.0);
    } else {
        vec4 source = IMG_NORM_PIXEL(inputImage, uv);
        float ghost = max(0.0, IMG_NORM_PIXEL(maskHistory, uv).r - mask);
        vec3 cool = source.rgb * vec3(0.30, 0.60, 0.85);
        vec3 warm = min(source.rgb * vec3(1.50, 0.95, 0.65) + vec3(0.20, 0.08, 0.025), vec3(1.0));
        vec3 trail = ghost * vec3(0.52, 0.20, 0.56);
        gl_FragColor = vec4(clamp(mix(cool, warm, mask) + trail, 0.0, 1.0), source.a);
    }
}
