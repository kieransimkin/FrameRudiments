"""Original GLSL for displaced oceans and exposure-aware, depth-layered rain."""

WATER_VERTEX = """#version 330
in vec2 in_grid;
uniform sampler2D displacement;
uniform sampler2D normals;
uniform float patch_size, camera_height, horizon, aspect;
out vec3 world_position, water_normal;
out float whitecap;
void main(){
    float z=1.0+in_grid.y*in_grid.y*1800.0;
    vec3 base=vec3(in_grid.x*z*.65*aspect,0,z);
    vec2 tex=base.xz/patch_size;
    vec4 d=textureLod(displacement,tex,0);
    vec3 p=base+d.xyz;
    world_position=p;
    water_normal=textureLod(normals,tex,0).xyz;
    whitecap=d.w;
    float distance=max(p.z,.1);
    float x=p.x/(.65*aspect);
    float y=(p.y-camera_height)/.65+(1.0-2.0*horizon)*distance;
    float depth=(1801.0+.1)/(1801.0-.1)*distance-2.0*1801.0*.1/(1801.0-.1);
    gl_Position=vec4(x,y,depth,distance);
}
"""

WATER_FRAGMENT = """#version 330
in vec3 world_position, water_normal;
in float whitecap;
out vec4 colour;
uniform sampler2D environment;
uniform int has_environment;
uniform float camera_height, horizon, roughness, fog_density;
uniform float transmission, reference_detail, refraction;
uniform vec2 resolution;
uniform vec3 water_colour, sky_colour, sun_colour, sun_direction;
vec3 sky(vec3 direction){
    vec3 tint=mix(sky_colour*.55,sky_colour*1.8,clamp(direction.y*.7+.4,0,1));
    if(has_environment==1){
        // Optional backplate approximation, explicitly not a measured HDRI.
        vec2 uv=vec2(.5+.5*direction.x,1.0-clamp(horizon-direction.y*.65,0.0,horizon));
        tint=pow(texture(environment,uv).rgb,vec3(2.2));
    }
    return tint;
}
void main(){
    vec3 n=normalize(water_normal);
    vec3 v=normalize(vec3(0,camera_height,0)-world_position);
    n=faceforward(n,-v,n);
    vec3 l=normalize(sun_direction), half_vector=normalize(l+v);
    float ndv=max(dot(n,v),.0001), ndl=max(dot(n,l),0.0);
    // Schlick reflectance for air/water (IOR 1.333), energy-bounded GGX lobe.
    float fresnel=.02037+.97963*pow(1.0-ndv,5.0);
    float a=max(.035,roughness*roughness), a2=a*a;
    float ndh=max(dot(n,half_vector),0.0);
    float denom=ndh*ndh*(a2-1.0)+1.0;
    float distribution=a2/(3.14159265*denom*denom);
    float k=(roughness+1.0)*(roughness+1.0)/8.0;
    float geometry=ndv/(ndv*(1.0-k)+k)*ndl/(ndl*(1.0-k)+k);
    vec3 reflected=sky(reflect(-v,n));
    vec3 transmitted=water_colour*(.32+.68*ndl);
    if(has_environment==1){
        // Preserve supplied surface detail while the native normal field refracts it.
        // This is a registered 2D backplate, not invented underwater geometry.
        vec2 screen_uv=gl_FragCoord.xy/resolution;
        vec2 offset=n.xz*refraction*(1.0-fresnel);
        vec3 detail=pow(texture(environment,clamp(screen_uv+offset,vec2(0),vec2(1))).rgb,vec3(2.2));
        transmitted=mix(transmitted,detail,reference_detail);
    }
    vec3 specular=sun_colour*min(8.0,distribution*geometry*fresnel/max(4.0*ndv,.001));
    vec3 rgb=mix(transmitted,reflected,fresnel)+specular;
    float foam=clamp(whitecap,0.0,1.0);
    rgb=mix(rgb,vec3(.66,.78,.8)*(.45+.55*ndl),foam*.85);
    float haze=1.0-exp(-fog_density*length(world_position));
    rgb=mix(rgb,sky(vec3(0,0,1)),haze);
    // LDR display encoding, with an explicit highlight roll-off.
    rgb=pow(max(rgb,vec3(0))/(vec3(1)+max(rgb,vec3(0))),vec3(1.0/2.2));
    float alpha=clamp(1.0-transmission*(1.0-fresnel)*(1.0-foam),.02,1.0);
    colour=vec4(rgb,alpha);
}
"""

RAIN_VERTEX = """#version 330
out vec2 quad;out float intensity;
uniform float seconds, aspect, density, shutter_seconds, fall_speed, wind, drive;
uniform vec2 resolution, light_position, seed;
float hash(float p){return fract(sin(p*127.1+dot(seed,vec2(.731,13.97)))*43758.5453);}
void main(){
    vec2 corners[6]=vec2[6](vec2(-1,-1),vec2(1,-1),vec2(-1,1),
                           vec2(-1,1),vec2(1,-1),vec2(1,1));
    quad=corners[gl_VertexID];
    float id=float(gl_InstanceID), depth=mod(id,3.0);
    float speed=fall_speed/18.0/(1.0+depth*.75);
    float horizontal=wind*.025/(1.0+depth*.75);
    vec2 center=vec2(fract(hash(id+3.7)+horizontal*seconds),
                     fract(hash(id+19.3)-speed*seconds));
    vec2 velocity=vec2(horizontal*resolution.x,-speed*resolution.y);
    vec2 direction=normalize(velocity), side=vec2(-direction.y,direction.x);
    float half_length=max(.6,length(velocity)*shutter_seconds*.5);
    float half_width=max(.25,resolution.y/1080.0*(.85-depth*.2));
    vec2 pixel=center*resolution+direction*quad.y*half_length+side*quad.x*half_width;
    float illuminated=.18+.82*exp(-length((center-light_position)*vec2(aspect,1))*1.5);
    float admitted=1.0-step(clamp(density*drive,0,1),hash(id+53.1));
    intensity=admitted*illuminated*(.72-depth*.18);
    gl_Position=vec4(pixel/resolution*2.0-1.0,0,1);
}
"""

RAIN_FRAGMENT = """#version 330
in vec2 quad;in float intensity;out vec4 colour;
void main(){
    if(intensity<=0)discard;
    float across=exp(-quad.x*quad.x*3.5);
    float along=smoothstep(-1.0,-.65,quad.y)*(1.0-smoothstep(.3,1.0,quad.y));
    colour=vec4(.65,.79,.9,clamp(across*along*intensity,0,.88));
}
"""
