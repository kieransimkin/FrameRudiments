/*{"ISFVSN":"2.0","DESCRIPTION":"An unchanged view of the pinned input image.","CREDIT":"FrameRudiments contributors",
"INPUTS":[{"NAME":"inputImage","TYPE":"image"}]}*/
void main() {
    gl_FragColor = IMG_THIS_NORM_PIXEL(inputImage);
}
