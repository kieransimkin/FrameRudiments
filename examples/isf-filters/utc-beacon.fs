/*{
  "ISFVSN":"2",
  "DESCRIPTION":"A camera-style clock stays pinned to the source timeline.",
  "CREDIT":"FrameRudiments contributors",
  "CATEGORIES":["Overlay","Utility"],
  "INPUTS":[
    {"NAME":"inputImage","TYPE":"image"},
    {"NAME":"hours24","TYPE":"bool","DEFAULT":true}
  ]
}*/
uvec2 glyphSize = uvec2(8,16);
const uvec4 font_data[96] = uvec4[96](
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x3c000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x3c424242, 0x00424242, 0x3c000000),
    uvec4(0x00000000, 0x00020202, 0x00020202, 0x00000000),
    uvec4(0x00000000, 0x3c020202, 0x3c404040, 0x3c000000),
    uvec4(0x00000000, 0x3c020202, 0x3c020202, 0x3c000000),
    uvec4(0x00000000, 0x00424242, 0x3c020202, 0x00000000),
    uvec4(0x00000000, 0x3c404040, 0x3c020202, 0x3c000000),
    uvec4(0x00000000, 0x3c404040, 0x3c424242, 0x3c000000),
    uvec4(0x00000000, 0x3c020202, 0x00020202, 0x00000000),
    uvec4(0x00000000, 0x3c424242, 0x3c424242, 0x3c000000),
    uvec4(0x00000000, 0x3c424242, 0x3c020202, 0x3c000000),
    uvec4(0x00000000, 0x00001800, 0x00001800, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000),
    uvec4(0x00000000, 0x00000000, 0x00000000, 0x00000000)
);
uint charCodeForDateByIndex(vec3 d, uint tIndex, bool monthFirst) {
    uint char_code = 0;
    if (tIndex == 2 || tIndex == 5) {
        char_code = 13;
    } else if (tIndex < 10) {
        int day = int(monthFirst ? d.z : d.y);
        int month = int(monthFirst ? d.y : d.z);
        int value = tIndex < 2 ? day : (tIndex < 5 ? month : int(d.x));
        int place = 1;
        if (tIndex == 0 || tIndex == 3 || tIndex == 8) place = 10;
        else if (tIndex == 6) place = 1000;
        else if (tIndex == 7) place = 100;
        char_code = 16 + (value/place)-(value/(10*place))*10;
    }
    return char_code;
}
uint charCodeForTimeInSecondsByIndex(float timeInSec, uint tIndex, bool showAMPM) {
    uint char_code = 0;
    if (tIndex == 2 || tIndex == 5) {
        char_code = 26;
    } else if (tIndex < 8) {
        float h = floor(timeInSec / 3600.);
        float m = mod(floor(timeInSec / 60.),60.);
        float s = mod(floor(timeInSec),60.);
        int val = int(tIndex < 2 ? (showAMPM ? mod(h,12.) : h) : (tIndex < 5 ? m : s));
        char_code = 16 + ((tIndex == 0 || tIndex == 3 || tIndex == 6) ? val/10 : val-(val/10)*10);
    }
    return char_code;
}
uint charCodeForTimeStampAtCell(uvec2 cellCoord) {
    uint char_code = 0;
    if (cellCoord.y == 0) {
        char_code = charCodeForDateByIndex(DATE.xyz, cellCoord.x, true);
    } else if (cellCoord.y == 1) {
        uint startIndex = (!hours24) ? cellCoord.x : cellCoord.x - 1;
        char_code = charCodeForTimeInSecondsByIndex(DATE.w, startIndex, !hours24);
    } else if (cellCoord.y == 2) {
        char_code = charCodeForTimeInSecondsByIndex(TIME, cellCoord.x, false);
    }
    return char_code;
}
float fillForCharCodeAtPixel(uint charCode, vec2 inTexCoord) {
    uvec4 char_data = font_data[charCode];
    vec2 uv = inTexCoord.xy;
    uv = mod(uv, glyphSize);
    uint localRow = uint(mod(uv.y - 1.0, 4.0));
    uv.y = glyphSize.y - uv.y + 1.0; uint fourRowsData = 0;
    if (uv.y < 4.0) fourRowsData = char_data.x;
    else if (uv.y < 8.0) fourRowsData = char_data.y;
    else if (uv.y < 12.0) fourRowsData = char_data.z;
    else if (uv.y < 16.0) fourRowsData = char_data.w;
    uint localCol = uint(uv.x);
    uint current_line = fourRowsData >> (8*localRow) & uint(0xff);
    uint current_pixel = (current_line >> (7-localCol)) & uint(0x01);

    return float(current_pixel);
}
void main() {
    vec2 pixel = vec2(gl_FragCoord.x-10.,RENDERSIZE.y-gl_FragCoord.y-11.);
    ivec2 thisCell = ivec2(floor(pixel/glyphSize));
    vec4 frame = IMG_THIS_PIXEL(inputImage);
    if (thisCell.x >= 0 && thisCell.x < 10 && thisCell.y >= 0 && thisCell.y < 3) {
        uint char_code = charCodeForTimeStampAtCell(uvec2(thisCell));
        vec2 at = vec2(pixel.x, 15.999 - mod(pixel.y,16.));
        float mark = fillForCharCodeAtPixel(char_code,at);
        vec3 ink = thisCell.y == 1 ? vec3(1.,.69,.27) : vec3(.7,.92,.94);
        frame.rgb = mix(frame.rgb*.21,ink,mark*.94);
    }
    if (length(pixel - vec2(86.,24.)) < 1.5 && mod(DATE.w,1.) < .5)
        frame.rgb = vec3(1.,.36,.20);
    gl_FragColor = frame;
}
