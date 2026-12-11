"""Original WebGL equations for flowing fog and three-dimensional snow.

Only the desktop GLSL interface is translated; no noise/shape approximation.
Source provenance and shader hashes are retained outside any private page body.
"""

FOG_VERTEX_WEBGL = """attribute vec2 aPosition;varying vec2 vUv;void main(){vUv=aPosition*.5+.5;gl_Position=vec4(aPosition,0.,1.);}"""

FOG_FRAGMENT_WEBGL = """
        precision mediump float;varying vec2 vUv;uniform vec2 uResolution;uniform float uTime;uniform float uWind;uniform vec2 uWindVector;uniform vec2 uWindOffset;
        float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453123);}
        float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1.,0.)),f.x),mix(hash(i+vec2(0.,1.)),hash(i+vec2(1.)),f.x),f.y);}
        float fbm(vec2 p){float v=0.,a=.54;mat2 r=mat2(.80,-.60,.60,.80);for(int i=0;i<5;i++){v+=a*noise(p);p=r*p*2.03+vec2(7.1,3.7);a*=.5;}return v;}
        void main(){
          vec2 p=vUv-.5;p.x*=uResolution.x/max(uResolution.y,1.);float t=uTime*.125;float windEnergy=clamp((uWind-.1)/.4,0.,1.);vec2 windShift=uWindOffset*vec2(.48,.36);float windPhase=dot(uWindOffset,vec2(.82,.47));
          vec2 curl=vec2(fbm(p*1.42+vec2(t*.52,-t*.31)+windShift),fbm(p*1.37+vec2(-t*.38,t*.47)+windShift*.72))- .5;
          vec2 q=p+windShift*.38+curl*(.62+windEnergy*.26)+uWindVector*(.025+windEnergy*.035)+vec2(sin(t*.66+p.y*3.4+windPhase*.9),cos(t*.49+p.x*2.8+windPhase*.31))*(.06+windEnergy*.035);
          float broad=fbm(q*1.72+vec2(t*.24,-t*.13));float detail=fbm(q*4.25-curl*1.12+vec2(-t*.31,t*.21));
          float path1=.075*sin(q.x*4.1+t*.48+detail*2.8+windPhase*.62)+.038*sin(q.x*10.7-t*.37+detail*4.1);
          float path2=-.27+.062*sin(q.x*5.8-t*.43+1.7+windPhase*.48)+.031*sin(q.x*13.4+t*.34);
          float path3=.29+.048*sin(q.x*7.2+t*.39+3.1+windPhase*.37)+.024*sin(q.x*16.0-t*.27);
          float band1=exp(-pow((p.y-path1)*9.2,2.0))*(.10+detail*1.04);
          float band2=exp(-pow((p.y-path2)*11.8,2.0))*(.08+broad*.88);
          float band3=exp(-pow((p.y-path3)*14.2,2.0))*(.06+detail*.72);
          float filaments=smoothstep(.66,.86,detail)*(.5+.5*sin((q.x-q.y*.7)*17.0+t*1.1+curl.x*8.0));
          vec2 midCurl=vec2(fbm(q*3.1+vec2(t*.48,-t*.32)),fbm(q*3.45+vec2(-t*.39,t*.44)))-.5;
          vec2 midQ=q+midCurl*.34;
          float middle=fbm(midQ*5.8+vec2(t*.51,-t*.36));
          float midPath=-.06+.047*sin(midQ.x*8.1-t*.46+middle*3.4)+.026*sin(midQ.x*17.2+t*.31);
          float midBand=exp(-pow((p.y-midPath)*13.4,2.0))*smoothstep(.38,.82,middle);
          float midPockets=smoothstep(.58,.84,middle)*(.35+.65*detail)*(.45+.55*sin((midQ.x+midQ.y)*11.0-t*.62));
          vec2 fineCurl=vec2(fbm(q*5.6+vec2(t*.72,-t*.46)),fbm(q*5.2+vec2(-t*.58,t*.63)))-.5;
          vec2 fineQ=q+fineCurl*.24;
          float micro=fbm(fineQ*8.4+vec2(t*.83,-t*.54));
          float finePath=.16+.034*sin(fineQ.x*12.0-t*.74+micro*4.8)+.018*sin(fineQ.x*25.0+t*.51);
          float fineBand=exp(-pow((p.y-finePath)*18.5,2.0))*smoothstep(.48,.82,micro);
          float granular=smoothstep(.56,.84,micro)*(.35+.65*detail)*(band1+band2+band3);
          float pockets=smoothstep(.64,.88,broad*.72+detail*.28);
          float vignette=smoothstep(1.04,.20,length(p*vec2(.72,1.0)));
          float density=clamp(band1*.78+band2*.61+band3*.44+pockets*.14+filaments*.11+midBand*.46+midPockets*.1+fineBand*.52+granular*.1,0.,1.)*vignette;
          vec3 cobalt=vec3(.13,.26,.50),snow=vec3(.78,.87,.98),ivory=vec3(.96,.91,.84),ember=vec3(.70,.23,.11);
          vec3 colour=mix(cobalt,snow,.40+detail*.34+middle*.10+micro*.12);colour*=.87+middle*.08+micro*.13;colour=mix(colour,ivory,band1*.12+midBand*.08+fineBand*.1);colour=mix(colour,ember,smoothstep(.55,1.,vUv.y)*smoothstep(.72,1.,vUv.x)*.10);
          gl_FragColor=vec4(colour,density*.38);
        }"""

SNOW_VERTEX_WEBGL = """
      attribute vec3 aPosition; attribute float aSize; attribute float aAlpha; attribute float aSeed; attribute float aShape; attribute float aWarmth;
      uniform mat4 uProjection; uniform float uTime; uniform float uDpr;
      varying float vAlpha; varying float vSeed; varying float vShape; varying float vWarmth; varying float vSpin;
      void main(){
        vec3 p=aPosition;
        float nearFactor=1.0-clamp((-p.z-3.0)/19.0,0.0,1.0);
        p.x+=sin(uTime*(.18+aSeed*.16)+aSeed*41.0)*(.025+nearFactor*.16);
        p.z+=sin(uTime*.11+aSeed*27.0)*(.04+nearFactor*.09);
        gl_Position=uProjection*vec4(p,1.0);
        gl_PointSize=clamp(aSize*uDpr*(3.0+19.0/max(3.0,-p.z)),1.0,22.0);
        vAlpha=aAlpha*mix(.48,1.0,nearFactor); vSeed=aSeed; vShape=aShape; vWarmth=aWarmth; vSpin=uTime*(.11+aSeed*.24)+aSeed*47.0;
      }"""

SNOW_FRAGMENT_WEBGL = """
      precision mediump float; varying float vAlpha; varying float vSeed; varying float vShape; varying float vWarmth; varying float vSpin;
      void main(){
        vec2 q=gl_PointCoord-vec2(.5);float cs=cos(vSpin),sn=sin(vSpin);q=mat2(cs,-sn,sn,cs)*q;float angle=atan(q.y,q.x),r=length(q),mask=0.;
        if(vShape<.38){float edge=.46+.055*sin(angle*5.0+vSeed*29.0)+.025*sin(angle*9.0-vSeed*17.0);mask=smoothstep(edge,edge-.15,r);}
        else if(vShape<.76){float arms=pow(abs(cos(angle*3.0+vSeed*2.2)),10.0);float branches=pow(abs(cos(angle*6.0-vSeed*4.0)),18.0);float edge=.17+arms*.27+branches*.055;mask=max(smoothstep(edge,edge-.065,r),smoothstep(.16,.06,r)*.72);}
        else{vec2 crystal=vec2(q.x*(.56+vSeed*.22),q.y*(1.45+vSeed*.42));float d=length(crystal);float rough=.025*sin(angle*4.0+vSeed*31.0);mask=smoothstep(.43+rough,.29+rough,d);}
        float alpha=mask*vAlpha*(.82+vSeed*.18);
        if(alpha<.012) discard;
        vec3 cold=vec3(.86,.92,1.0); vec3 ivory=vec3(.98,.94,.88); vec3 ember=vec3(1.0,.70,.45);
        vec3 colour=mix(mix(cold,ivory,vSeed*.46),ember,vWarmth*.24);
        gl_FragColor=vec4(colour,alpha);
      }"""

SOURCE_SHA256 = {
    "FOG_VERTEX_WEBGL": "021a38474591e2d3cf3b0f74794acb15cf627fcf9b3ea319c21188963b866fe3",
    "FOG_FRAGMENT_WEBGL": "548c0c2181b58ea07a6dd5cc5e7fe27706948b69a842ca7decdaea10e3e3f992",
    "SNOW_VERTEX_WEBGL": "185a0f054bb2dec2527bbdb097226c4fece081179f2714aeb4e62a2e8604b794",
    "SNOW_FRAGMENT_WEBGL": "6c4274d9302cbf5333e2ecdf89b97eb3cf01efcfff1228aa51af7da67b685703",
}


def desktop(source, *, vertex=False):
    """Translate WebGL 1 declarations to desktop GLSL, preserving equations."""
    source = source.replace("precision mediump float;", "")
    source = source.replace("attribute ", "in ")
    source = source.replace("varying ", "out " if vertex else "in ")
    if not vertex:
        source = "out vec4 weatherColour;\n" + source.replace("gl_FragColor", "weatherColour")
    return "#version 330\n" + source


def snow_atlas_shaders():
    """Retain the snow vertex motion; select a registered atlas tile per point."""
    vertex = SNOW_VERTEX_WEBGL.replace(
        "attribute vec3 aPosition;", "attribute float aCell; varying float vCell; attribute vec3 aPosition;"
    ).replace("vec3 p=aPosition;", "vCell=aCell; vec3 p=aPosition;")
    fragment = """
      uniform sampler2D uAtlas;
      uniform vec2 uGrid;
      uniform vec2 uCellPixels;
      varying float vCell; varying float vAlpha; varying float vSeed;
      varying float vShape; varying float vWarmth; varying float vSpin;
      void main(){
        vec2 q=gl_PointCoord-vec2(.5);
        float cs=cos(vSpin),sn=sin(vSpin);
        vec2 p=mat2(cs,-sn,sn,cs)*q+vec2(.5);
        if(any(lessThan(p,vec2(0.))) || any(greaterThan(p,vec2(1.)))) discard;
        vec2 cell=vec2(mod(vCell,uGrid.x),floor(vCell/uGrid.x));
        vec2 inside=(vec2(.5)+p*(uCellPixels-vec2(1.)))/uCellPixels;
        vec4 texel=texture(uAtlas,(cell+inside)/uGrid);
        float alpha=texel.a*vAlpha*(.82+vSeed*.18);
        if(alpha<.012 || vShape<0.) discard;
        vec3 tint=mix(vec3(1.),vec3(1.,.80,.60),vWarmth*.24);
        gl_FragColor=vec4(texel.rgb*tint,alpha);
      }"""
    # Keep the original vertex layout while still referencing both attributes.
    return vertex, fragment
