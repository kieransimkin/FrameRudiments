/*{"ISFVSN":2,"DESCRIPTION":"An unchanged view of the pinned input image.","CREDIT":"FrameRudiments contributors",
"INPUTS":[{"NAME":"inputImage","TYPE":"image","DEFAULT":null}],"PASSES":[{"NAME":"Untreated","MAIN":"main"}]}*/
void main() {
    gl_FragColor = IMG_NORM_PIXEL(inputImage, vv_FragNormCoord);
}
