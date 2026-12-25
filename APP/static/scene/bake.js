// The still part of a map, painted once: ground, water, props and walls, lit together by one sun with real shadows.
// Everything works in squares; x to the right, y down. Heights are in squares too (1 = 5 ft).
export const QUAD = `#version 300 es
precision highp float;
in vec2 corner; out vec2 at; uniform vec2 uSize;
void main(){ at = corner * uSize; gl_Position = vec4(corner * 2. - 1., 0., 1.); }`;

// 1. Ground. Layers lie over each other in map order; the edge of each is moved by noise and by the relief of both.
export const GROUND = n => `#version 300 es
precision highp float; precision highp sampler2DArray;
in vec2 at; layout(location=0) out vec4 oColor; layout(location=1) out vec4 oNormal;
uniform sampler2DArray uDiff, uRelief, uMask; uniform sampler2D uNoise; uniform vec2 uSize;
uniform float uSpan[${n}], uEdge[${n}], uHex[${n}], uSink[${n}]; uniform vec3 uTint[${n}]; uniform int uTex[${n}], uKind[${n}], uCount;   // uKind: 1 water, 2 ice
uniform vec2 uFlow;
vec2 hash(vec2 p){ return fract(sin(vec2(dot(p,vec2(127.1,311.7)),dot(p,vec2(269.5,183.3))))*43758.5453); }
float noise(vec2 p){ return texture(uNoise,p).r; }
// Fine detail steps back behind its own blurred self, so creatures and effects stand out from the ground.
vec3 calm(vec3 c, vec3 wide, float k){ return wide+(c-wide)*k; }
// A picture without visible repeats: three randomly shifted and turned copies, blended where their relief is highest.
// px: how much ground one pixel covers. A pixel's neighbours may have left this layer out, so no differences between them here.
void tile(int layer, vec2 p, float px, float span, bool hex, out vec3 c, out vec3 r){
  vec2 dx=vec2(px/span,0.), dy=dx.yx; float wide=log2(float(textureSize(uDiff,0).x)*(hex?1.1:.42)/span);
  if(!hex){ c=calm(textureGrad(uDiff,vec3(p,layer),dx,dy).rgb,textureLod(uDiff,vec3(p,layer),wide).rgb,.52); r=calm(textureGrad(uRelief,vec3(p,layer),dx,dy).rgb,vec3(.5),.72); return; }
  vec2 s=mat2(1.,0.,-.57735,1.1547)*p*2.6; vec2 b=floor(s); vec3 t=vec3(fract(s),0.); t.z=1.-t.x-t.y;
  vec2 v[3]; vec3 w;
  if(t.z>0.){ w=vec3(t.z,t.y,t.x); v[0]=b; v[1]=b+vec2(0,1); v[2]=b+vec2(1,0); }
  else { w=vec3(-t.z,1.-t.y,1.-t.x); v[0]=b+vec2(1,1); v[1]=b+vec2(1,0); v[2]=b+vec2(0,1); }
  vec3 cs[3], rs[3], soft=vec3(0.);
  for(int i=0;i<3;i++){ vec2 h=hash(v[i]); float a=(h.x-.5)*6.283; mat2 m=mat2(cos(a),sin(a),-sin(a),cos(a));
    vec3 q=vec3(m*p+h*7.,layer); cs[i]=textureGrad(uDiff,q,m*dx,m*dy).rgb; soft+=textureLod(uDiff,q,wide).rgb*w[i]; rs[i]=textureGrad(uRelief,q,m*dx,m*dy).rgb;
    rs[i].xy=(vec2(rs[i].x-.5,.5-rs[i].y)*m)*vec2(1,-1)+.5; }
  vec3 k=pow(w,vec3(4.))*(.25+vec3(rs[0].z,rs[1].z,rs[2].z)); k=pow(k,vec3(1.6)); k/=k.x+k.y+k.z;
  c=calm(cs[0]*k.x+cs[1]*k.y+cs[2]*k.z,soft,.46); r=calm(rs[0]*k.x+rs[1]*k.y+rs[2]*k.z,vec3(.5),.55);
}
vec2 stray(vec2 p){ return (vec2(noise(p*.11),noise(p*.11+.5))-.5)*4.2+(vec2(noise(p*.43+.7),noise(p*.43+.2))-.5)*1.5; }   // borders wander
float mask(int i, vec2 p){ return texture(uMask,vec3((p+2.)/(uSize+4.),i)).r; }
void main(){
  vec3 c, r; float px=length(dFdx(at)); tile(uTex[0], at/uSpan[0], px, uSpan[0], uHex[0]>0., c, r); c*=uTint[0];
  float n1=noise(at*.11), n2=noise(at*.031+.3), n3=noise(at*.43+.7), wet=0.;
  vec2 lip=vec2(0.);
  float water=uKind[0]==1?1.:0., wm=water, ice=uKind[0]==2?1.:0., im=ice;
  const vec2 E=vec2(.02,0.); vec2 to=stray(at), toX=stray(at+E), toY=stray(at+E.yx);
  for(int i=1;i<uCount;i++){
    float e=uEdge[i], m=mask(i,at+to*e); if(m<.004) continue;
    vec3 c2, r2; tile(uTex[i], at/uSpan[i], px, uSpan[i], uHex[i]>0., c2, r2); c2*=uTint[i];
    float k=m-.5+(noise(at*1.3)-.5)*.5*e+(r2.z-r.z)*(e>.3?.7:.12), soft=.03+e*.13; k=smoothstep(-soft,soft,k);
    lip+=vec2(mask(i,at+E+toX*e)-m,m-mask(i,at+E.yx+toY*e))/E.x*uSink[i]*4.;   // the rim of a path or bed is a small slope
    c=mix(c,c2,k); r=mix(r,r2,k);
    water=mix(water,uKind[i]==1?1.:0.,k); wm=uKind[i]==1?max(wm,m):wm*(1.-k);
    ice=mix(ice,uKind[i]==2?1.:0.,k); im=uKind[i]==2?max(im,m):im*(1.-k);
  }
  // the hand of a painter: large slow changes of tone, darker hollows
  c*=mix(.84,1.12,smoothstep(.3,.72,n2*.6+n1*.4)); c=mix(c,c*vec3(1.09,1.0,.84),smoothstep(.5,.75,noise(at*.05+.6))*.8);
  c*=mix(.84,1.08,smoothstep(.1,.75,r.z));
  vec2 n=(r.xy-.5)*vec2(2.)*1.25-lip;
  if(ice>.001){   // a frozen lake: dark clear ice and milky ice, long pale cracks, strings of bubbles, snow blown against the shore
    vec2 sway=(vec2(n3,noise(at*.43+.2))-.5)*.10; float milk=smoothstep(.36,.68,n1*.65+n2*.35), far=smoothstep(.5,.95,im+(n1-.5)*.2);
    vec4 wide=texture(uNoise,at*.036+sway*.5), fine=texture(uNoise,at*.115+sway+.4), dots=texture(uNoise,at*.62+sway);
    vec3 b=mix(vec3(.26,.345,.38),vec3(.39,.47,.505),milk*.75+.2*(1.-far)); b*=1.+(n3-.5)*.16;
    float split=smoothstep(.022,.002,wide.a), vein=smoothstep(.05,.0,fine.a)*smoothstep(.40,.66,n1);
    b=mix(b,vec3(.68,.76,.79),split*.8+vein*.35); b=mix(b,vec3(.62,.71,.75),smoothstep(.13,.07,dots.b)*smoothstep(.56,.70,noise(at*.19+.8))*.55);
    float shore=smoothstep(.86,.52,im+(n3-.5)*.34+(n1-.5)*.2); b=mix(b,vec3(.66,.71,.76),shore);
    c=mix(c,b,ice); n=mix(n,vec2(split*.12)+(r.xy-.5)*shore,ice);
  }
  if(wm>.004){
    float bank=smoothstep(.12,.5,wm+(n1-.5)*.2); wet=bank;
    c=mix(c,c*vec3(.52,.50,.46),bank*(1.-water));
    if(water>.001){
      float depth=smoothstep(.46,.98,wm+(n1-.5)*.22+(n3-.5)*.08);
      // slow swells along the flow, fine ripples over them; the sky lies on the slopes that face the light
      vec2 f=normalize(uFlow+1e-5), sd=vec2(-f.y,f.x), wob=vec2(n1,noise(at*.11+.5))-.5, q=vec2(dot(at,sd)*.30,dot(at,f)*.12)+wob*.35, q2=vec2(dot(at,sd)*.72,dot(at,f)*.40)+wob*.6;
      vec2 e=vec2(.012,0.), wave=vec2(noise(q+e)-noise(q-e),noise(q+e.yx)-noise(q-e.yx))*1.6+vec2(noise(q2+e)-noise(q2-e),noise(q2+e.yx)-noise(q2-e.yx))*.9;
      float slope=dot(wave,vec2(.62,.55));
      vec3 bed=c*vec3(.70,.80,.68), deep=vec3(.10,.205,.20);
      vec3 body=mix(bed,deep,depth*.86); body*=1.+slope*.9;
      body=mix(body,vec3(.42,.55,.56),smoothstep(.02,.34,slope)*.25*(.4+.6*depth)); body+=vec3(.55,.60,.55)*smoothstep(.27,.44,slope)*.18*depth;
      float line=wm-.47+(n3-.5)*.10, foam=smoothstep(.0,.03,line)*smoothstep(.13,.03,line)*smoothstep(.45,.65,noise(at*.9+n1));
      body=mix(body,vec3(.66,.72,.68),foam*.38);
      c=mix(c,body,water); n=mix(n,wave*.20,water);
    }
  }
  oColor=vec4(c,1.); oNormal=vec4(n*.5+.5,0.,1.);
}`;

// 2. Props: a turned picture; the surface direction turns with it. The same quad writes the height map.
export const SPRITE_V = `#version 300 es
precision highp float;
in vec2 corner; out vec2 uv; out vec2 at; uniform vec2 uSize; uniform vec4 uBox; uniform vec2 uTurn; uniform vec2 uUV;
void main(){ vec2 q=(corner-.5)*uBox.zw; at=uBox.xy+vec2(q.x*uTurn.x-q.y*uTurn.y,q.x*uTurn.y+q.y*uTurn.x);
  uv=vec2(corner.x*uUV.x+uUV.y,corner.y); gl_Position=vec4(at/uSize*2.-1.,0.,1.); }`;
export const SPRITE = `#version 300 es
precision highp float;
in vec2 uv; in vec2 at; layout(location=0) out vec4 oColor; layout(location=1) out vec4 oNormal;
uniform sampler2D uPic, uSurf, uNoise; uniform vec2 uTurn; uniform vec4 uTone;
void main(){ vec4 c=texture(uPic,uv); vec3 s=texture(uSurf,uv).rgb; if(c.a<.004) discard;
  vec2 n=(s.xy-.5)*vec2(1.,-1.); n=vec2(n.x*uTurn.x-n.y*uTurn.y,n.x*uTurn.y+n.y*uTurn.x)*vec2(1.,-1.);
  float v=texture(uNoise,at*.09+uTone.w).r;
  oColor=vec4(c.rgb*uTone.rgb*(.86+.28*v),c.a); oNormal=vec4((n+.5)*c.a,0.,c.a); }`;
export const HEIGHT = `#version 300 es
precision highp float;
in vec2 uv; in vec2 at; out vec4 o; uniform sampler2D uPic, uSurf; uniform vec2 uRise; uniform float uCanopy;
void main(){ if(texture(uPic,uv).a<.35) discard; float h=uRise.x+texture(uSurf,uv).b*uRise.y;
  o=uCanopy>0.?vec4(0.,h,0.,1.):vec4(h,0.,0.,1.); }`;

// 3. Light: sun from the upper left, shadows by walking towards it through the height map (its exact
// heights: blended at the rim of a roof they would be a thin fence of their own), darker corners, warm and cool tones.
export const LIGHT = `#version 300 es
precision highp float;
in vec2 at; out vec4 o; uniform vec2 uSize; uniform sampler2D uColor, uNormal, uHeight, uNoise, uHouse;
uniform float uCanopy; uniform vec3 uSun, uSky; uniform float uSlope; uniform vec2 uTo;
void main(){
  vec2 p=at/uSize; vec4 c=texture(uColor,p); vec3 s=texture(uNormal,p).rgb;
  if(uCanopy>0.){ if(c.a<.004){ o=vec4(0); return; } c.rgb/=c.a; s/=texture(uNormal,p).a; }
  vec2 H=texture(uHeight,p).rg; float h=(uCanopy>0.?H.g:H.r)+.015;
  vec2 to=uTo; float lit=1., jit=texture(uNoise,at*3.1).g*.5+.5, grain=fract(52.983*fract(dot(gl_FragCoord.xy,vec2(.06711,.00584))));
  const int N=128; float far=uCanopy>0.?3.2:7.5;
  for(int i=0;i<N;i++){
    float t=(float(i)+grain)/float(N); t=t*t*far+.02; vec2 q=(at+to*t)/uSize; if(q.x<0.||q.y<0.||q.x>1.||q.y>1.) break;
    vec2 k=texelFetch(uHeight,ivec2(q*vec2(textureSize(uHeight,0))),0).rg; float z=h+t*uSlope, soft=.05+t*.16;
    float hit=smoothstep(-soft,soft*.35,k.r-z);
    hit=max(hit,smoothstep(-soft,soft*.35,k.g-z)*(uCanopy>0.?1.:smoothstep(.36,.5,z/max(k.g,.01))));
    lit=min(lit,1.-hit);
  }
  // A room under a roof has its own even light: it is only looked at with the roof off.
  float room=uCanopy>0.?0.:step(.5,texture(uHouse,p).r); lit=max(lit,room*.8);
  float occ=0.;
  for(int i=0;i<14;i++){ float a=float(i)*2.39996+jit*6.28, d=.07+1.15*pow(float(i)/14.,1.5); vec2 q=(at+vec2(cos(a),sin(a))*d)/uSize;
    vec2 k=textureLod(uHeight,q,0.).rg; float top=uCanopy>0.?k.g:max(k.r,0.); occ+=clamp((top-h)/(d*1.1+.14),0.,1.); 
    if(uCanopy<=0.) occ+=clamp(k.g-h,0.,1.)*.22*(1.-room); }
  occ=exp(-occ/14.*1.9);
  vec2 n=(s.xy-.5)*2.*vec2(1.,-1.); vec3 N3=normalize(vec3(n,sqrt(max(.06,1.-dot(n,n)))));
  vec3 L=normalize(vec3(to,uSlope)); float d=max(dot(N3,L),0.)/L.z;
  if(uCanopy>0.) d=mix(d,1.,.18);
  vec3 light=uSky*occ*(.72+.28*N3.z+.10*dot(n,to))+uSun*d*lit*mix(1.,occ,.35);
  vec3 r=c.rgb*c.rgb*light; // pictures are stored bent; squaring is close enough to straight light
  r=r/(1.+r*.40)*1.22; r=sqrt(r);
  float g=dot(r,vec3(.3,.59,.11)); r=mix(vec3(g),r,.96); r=mix(r,r*r*(3.-2.*r),.26);
  o=vec4(clamp(r,0.,1.)*(uCanopy>0.?c.a:1.),uCanopy>0.?c.a:1.-texture(uNormal,p).b*.5);   // alpha below 1 marks natural cliffs
}`;

// One tiling picture of noise everything else draws from: two soft noises, cells, and the gaps between cells.
export const NOISE = `#version 300 es
precision highp float; in vec2 at; out vec4 o;
vec2 h2(vec2 p){ return fract(sin(vec2(dot(p,vec2(127.1,311.7)),dot(p,vec2(269.5,183.3))))*43758.5453); }
float grad(vec2 p, float per, float s){ vec2 i=floor(p), f=fract(p), u=f*f*f*(f*(f*6.-15.)+10.); float r[4];
  for(int k=0;k<4;k++){ vec2 c=vec2(k&1,k>>1), g=h2(mod(i+c,per)+s)*2.-1.; r[k]=dot(normalize(g+1e-4),f-c); }
  return mix(mix(r[0],r[1],u.x),mix(r[2],r[3],u.x),u.y); }
float soft(vec2 p, float per, float s){ float v=0., a=1.; for(int i=0;i<5;i++){ v+=a*grad(p*per,per,s+float(i)*17.); per*=2.; a*=.5; } return clamp(.5+v*.62,0.,1.); }
void main(){ float per=6.; vec2 q=at*per, i=floor(q); float a=9., b=9.;
  for(int y=-1;y<2;y++) for(int x=-1;x<2;x++){ vec2 c=i+vec2(x,y); float d=length(c+.12+.76*h2(mod(c,per)+5.)-q); if(d<a){ b=a; a=d; } else b=min(b,d); }
  o=vec4(soft(at,5.,3.),soft(at,8.,91.),clamp(a,0.,1.),b-a); }`;

// 4. Masses: cliffs, thick built walls and roofs, all drawn from the distance to their own outline.
export const MASS = part => `#version 300 es
precision highp float; precision highp sampler2DArray;
in vec2 at; ${part === "paint" ? "layout(location=0) out vec4 oColor; layout(location=1) out vec4 oNormal;" : "out vec4 oHigh;"}
uniform sampler2DArray uDiff, uRelief; uniform sampler2D uField, uNoise; uniform vec4 uFieldBox; uniform vec2 uRise, uTile; uniform vec3 uTint, uCap; uniform float uSpan, uSeed, uCanopy; uniform int uTex, uKind;
float F(vec2 p){ return texture(uField,(p-uFieldBox.xy)/uFieldBox.zw).r; } float N(vec2 p){ return texture(uNoise,p).r; }
void ground(vec2 p, float span, out vec3 c, out vec3 r){ c=texture(uDiff,vec3(p/span,uTex)).rgb*uTint; r=texture(uRelief,vec3(p/span,uTex)).rgb; }
// rock: a steep broken face up to a lip, then a worn top that is nearly level
float rock(vec2 p, float relief){ float d=F(p)+(N(p*.10+uSeed)-.5)*.95+(N(p*.31+uSeed)-.5)*.50; float hi=smoothstep(-.02,.26,d)*.50+smoothstep(.30,.56,d+(relief-.5)*.25)*.38+smoothstep(.8,1.9,d)*.12; return uRise.x+uRise.y*hi+(relief-.5)*.07*step(.0,d)+(N(p*.20+.4)-.5)*.30*smoothstep(.5,1.3,d); }
// built: straight sides and a low parapet around the top
float built(vec2 p){ float d=F(p); return uRise.x+uRise.y+.16*smoothstep(.30,.27,d); }
// roof: rises from every side to the ridge; rows of tiles run down the slope
void roof(vec2 p, out vec3 c, out vec2 n, out float h){
  float d=F(p)+.34; vec2 e=vec2(.11,0.); vec2 g=vec2(F(p+e)-F(p-e),F(p+e.yx)-F(p-e.yx))/.22; vec2 up=abs(g.x)>abs(g.y)?vec2(sign(g.x),0.):vec2(0.,sign(g.y)), along=vec2(-up.y,up.x);
  float u=dot(p,along), s=d*1.0; h=uRise.x+min(d,uRise.y/.62)*.62; float age=N(p*.10+uSeed), fine=N(p*.9+uSeed);
  float cap=smoothstep(.90,.62,max(abs(g.x),abs(g.y)));
  if(uTile.x<.5){                                        // thatch and bark: long straws down the slope
    float straw=N(vec2(u*2.7,s*.16)+uSeed), row=fract(s*1.15+(N(vec2(u*.5,uSeed))-.5)*.35); c=uTint*(.55+.75*straw)*(.80+.30*smoothstep(0.,.35,row)); n=-up*.42+along*(straw-.5)*.9; h+=straw*.05;
  } else {
    float U=u*uTile.x, V=s*uTile.y, iu=floor(U), fu=fract(U)-.5, tube=smoothstep(.27,.21,abs(fu)), fv=fract(V+(tube>.5?.5:0.)), iv=floor(V+(tube>.5?.5:0.)), tone=fract(sin(dot(vec2(iu,iv),vec2(12.9,78.2))+uSeed)*43758.5);
    float round_=tube>.5?fu/.25:(fu-sign(fu)*.5)/.25; n=-up*.40+along*(tube>.5?round_*.85:round_*.55);
    c=uTint*(.74+.38*tone)*(tube>.5?1.10:.70)*mix(.62,1.,smoothstep(.0,.20,fv))*(1.+.18*smoothstep(.80,1.,fv)); n-=up*(1.-smoothstep(.0,.16,fv))*.5; h+=tube*.05;
    if(d<.13){ c=uCap*(.7+.5*smoothstep(.24,.12,length(vec2(fu,(d-.065)*uTile.x*1.0)))); n=up*-.55; }
  }
  c*=.80+.42*age; c=mix(c,vec3(.27,.33,.17)*(.7+.6*fine),smoothstep(.60,.80,age)*smoothstep(.35,.7,fine)*uCanopy*.55);
  float seg=fract((abs(g.x)>abs(g.y)?p.y:p.x)*2.2); c=mix(c,uCap*(.75+.45*fine)*mix(.72,1.,smoothstep(0.,.16,seg)),cap); n=mix(n,g*-.25,cap); h+=cap*.14;
}
void main(){ vec3 c, r=vec3(.5); vec2 n; float h, d=F(at), a;
  if(uKind==2){ roof(at,c,n,h); a=smoothstep(-.34,-.31,d); }
  else if(uKind==1){ ground(at,uSpan,c,r); h=built(at); a=smoothstep(.0,.03,d); n=(r.xy-.5)*vec2(1.,-1.); float lip=smoothstep(.30,.27,d); c*=mix(.92,1.12,lip)*mix(1.,.55,smoothstep(.025,.0,abs(d-.285))); }
  else { ground(at,uSpan,c,r); h=rock(at,r.z); vec2 e=vec2(.06,0.); n=-vec2(rock(at+e,r.z)-rock(at-e,r.z),rock(at+e.yx,r.z)-rock(at-e.yx,r.z))/.12*.34; n=n/(1.+length(n)*.62);
    a=smoothstep(uRise.x+.06,uRise.x+.26,h); float top=smoothstep(uRise.x+uRise.y*.62,uRise.x+uRise.y*.86,h), wide=log2(float(textureSize(uDiff,0).x)*.42/uSpan), grain=N(vec2(dot(at,vec2(.8,.6)),dot(at,vec2(-.6,.8))*3.)*.35+uSeed);
    vec3 far=textureLod(uDiff,vec3(at/uSpan,uTex),wide).rgb*uTint; float grey=dot(far,vec3(.3,.59,.11)), pale=smoothstep(.26,.38,grey);   // snow needs no lightening and bears no moss
    vec3 worn=mix(far,vec3(grey),.35)*mix(1.42,1.,pale)+(c-far)*.55, face=mix(c,vec3(grey)*vec3(.95,.97,1.05),.4)*(1.15+.9*grain)*mix(1.45,.8,smoothstep(-.35,.35,dot(n,vec2(.78,.63))));   // the top is pale and worn, the face dark and broken
    c=mix(face,worn,top); n+=(r.xy-.5)*vec2(1.,-1.)*mix(.9,.35,top); c=mix(c,c*vec3(.74,.88,.56),smoothstep(.56,.74,N(at*.13+.2))*top*.6*(1.-pale)); }
  if(a<.02) discard;
  ${part === "paint" ? "oColor=vec4(c*a,a); oNormal=vec4((n*.5*vec2(1.,-1.)+.5)*a,uKind==0?a:0.,a);" : "oHigh=uCanopy>0.?vec4(0.,h,0.,1.):vec4(h,0.,0.,1.);"}
}`;

// Everything a frame shares: what is seen, how bright each square is, and the lamps on the map.
export const LIT = `
uniform sampler2D uSeenA, uSeenB, uKnown, uLevel; uniform float uSeenMix; uniform vec4 uLamp[24]; uniform vec3 uLampC[24]; uniform int uLamps;
float seen(vec2 p){ vec2 q=p/uSize; return mix(texture(uSeenA,q).a,texture(uSeenB,q).a,uSeenMix); }
vec3 shine(vec3 c, vec2 p){ float l=texture(uLevel,p/uSize).r; vec3 b=c*c*mix(vec3(.10,.13,.22),vec3(1.),smoothstep(0.,1.,l)*.85+.15*l), glow=vec3(0.);
  for(int i=0;i<uLamps;i++){ float r=length(p-uLamp[i].xy), k=smoothstep(uLamp[i].z,uLamp[i].w*.35,r); if(k>0.) glow+=uLampC[i]*k*k*(.45+.75*exp(-r*r*.9)); }
  glow*=smoothstep(.0,.4,l)*seen(p); b=b*(1.+glow*.75)+glow*.018; return sqrt(b); }
vec4 veil(vec2 p, float cliff){ float s=seen(p), k=texture(uKnown,p/uSize).a; float a=(1.-s)*mix(.985-cliff*.24,.46,k); vec3 c=mix(vec3(.027,.036,.056)*(.55+.9*texture(uNoise,p*.045).r),vec3(.03,.038,.055),k); return vec4(c*a,a); }
`;
const FRAME = `#version 300 es
precision highp float; in vec2 at; out vec4 o; uniform vec2 uSize; uniform sampler2D uNoise;`;

// The still picture as one quad, with what the fight has left on the ground and the grid on it.
export const SHOW = `${FRAME} uniform sampler2D uMap, uMarks; uniform float uGrid; ${LIT}
void main(){ vec3 c=texture(uMap,at/uSize).rgb; vec4 m=texture(uMarks,at/uSize); c=shine(c*(1.-m.a)+m.rgb*(.45+1.1*dot(c,vec3(.3,.59,.11))),at); vec2 w=fwidth(at), g=abs(fract(at-.5)-.5)/w; float l=1.-smoothstep(.35,1.15,min(g.x,g.y));
  c=mix(c,mix(c+.09,c*.50,smoothstep(.10,.30,dot(c,vec3(.33)))),l*uGrid); o=vec4(c,1.); }`;
export const VEIL = `${FRAME} uniform sampler2D uMap; ${LIT}
void main(){ o=veil(at,smoothstep(.97,.6,texture(uMap,at/uSize).a)); }`;
// Crowns and roofs above the creatures; they thin out over anyone standing below. A roof opens for who is in its house,
// a room that is seen from outside shows through it (uHome.x), and a house once seen keeps its roof out of the dark (uHome.y).
export const ROOFED = `uniform sampler2D uHouse; uniform float uFade[32]; uniform vec2 uHome[32];
float roofed(vec2 p){ int place=int(texture(uHouse,p/uSize).r*255.+.5), house=place&127; return uFade[house]*(place>127?1.-uHome[house].x*smoothstep(.65,1.,seen(p)):1.); }`;
export const CANOPY = `${FRAME} uniform sampler2D uMap; uniform vec3 uUnder[32]; uniform int uCount; ${LIT} ${ROOFED}
void main(){ vec4 c=texture(uMap,at/uSize); if(c.a<.004) discard; float k=1.;
  for(int i=0;i<uCount;i++) k=min(k,smoothstep(uUnder[i].z*.95,uUnder[i].z*1.9,length(at-uUnder[i].xy)));
  c*=mix(.16,1.,k)*roofed(at); c.rgb=shine(c.rgb/max(c.a,.001),at)*c.a; vec4 v=veil(at,0.)*(1.-uHome[int(texture(uHouse,at/uSize).r*255.+.5)&127].y); o=vec4(c.rgb*(1.-v.a)+v.rgb*c.a,c.a); }`;

// Things that can move, break or open: lit pictures with a soft shadow, many at once.
export const THING_V = `#version 300 es
precision highp float;
in vec2 corner; in vec4 iBox, iMore; out vec2 uv, at, turn; out float tone, show, far; uniform vec4 uView;
void main(){ vec2 half_=iBox.zw*.5+.35, q=(corner*2.-1.)*half_; turn=iMore.xy; tone=iMore.z; show=fract(iMore.w)*1.0001; far=floor(iMore.w)/16.;
  at=iBox.xy+vec2(q.x*turn.x-q.y*turn.y,q.x*turn.y+q.y*turn.x); uv=q/iBox.zw+.5; vec2 c=(at-uView.xy)*uView.zw; gl_Position=vec4(c.x*2.-1.,1.-c.y*2.,0.,1.); }`;
export const THING = `#version 300 es
precision highp float; in vec2 uv, at, turn; in float tone, show, far; out vec4 o; uniform sampler2D uPic, uSurf, uNoise; uniform vec2 uSize, uTo, uSpan; uniform vec3 uSun, uSky; uniform float uShown; ${LIT}
void main(){ vec2 e=smoothstep(vec2(-.001),vec2(.001),uv)*smoothstep(vec2(1.001),vec2(.999),uv); vec4 c=texture(uPic,uv)*e.x*e.y; vec3 s=texture(uSurf,uv).rgb;
  vec2 n=(s.xy-.5)*vec2(1.,-1.); n=vec2(n.x*turn.x-n.y*turn.y,n.x*turn.y+n.y*turn.x)*2.; vec3 N=normalize(vec3(n,sqrt(max(.06,1.-dot(n,n))))), L=normalize(vec3(uTo,1.5));
  vec2 off=uTo*(.07+far*.18); off=vec2(off.x*turn.x+off.y*turn.y,-off.x*turn.y+off.y*turn.x)/uSpan; vec2 v=uv+off; float sh=0.; 
  for(int i=0;i<6;i++){ float a=float(i)*1.047; vec2 w=v+vec2(cos(a),sin(a))*.075/uSpan; vec2 k=step(vec2(0.),w)*step(w,vec2(1.)); sh+=textureLod(uPic,w,2.).a*k.x*k.y; } sh=sh/6.*.55;
  vec3 b=c.rgb/max(c.a,.001); b=b*b*tone*(uSky*(.72+.28*N.z)+uSun*max(dot(N,L),0.)/L.z); b*=.8; b=sqrt(b/(1.+b*.40)*1.22); b=mix(b,b*b*(3.-2.*b),.26); b=shine(b,at);
  o=vec4(b*c.a,c.a+sh*(1.-c.a))*show*uShown; }`;

// Weather over everything: 1 mist, 2 rain, 3 snow. It moves with the map, lies in its light, and stays out of rooms whose roof is off.
export const WEATHER = `${FRAME} uniform sampler2D uHouse; uniform float uTime, uFade[32]; uniform int uWeather; ${LIT}
float rnd(vec2 p){ return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453); }
void main(){ int place=int(texture(uHouse,at/uSize).r*255.+.5); float k=(place>127?uFade[place&127]:1.)*(.35+.65*seen(at)), a=0., w=fwidth(at.x), t=uTime; vec3 c=vec3(.93,.96,1.); if(k<.01) discard;
  if(uWeather==1){ a=smoothstep(.40,.72,textureLod(uNoise,at*.026+vec2(t*.004,t*.0015),2.).r*.62+textureLod(uNoise,at*.068-vec2(t*.006,-t*.002),2.).g*.42)*.36+.06; c=vec3(.80,.84,.87); }
  else for(int l=0;l<3;l++){ float f=float(l), s=uWeather==3?.75+f*.65:1.2+f*.8;
    if(uWeather==3){ vec2 q=at*s+vec2(t*(.34-.06*f)+sin(t*.5+at.y*.4+f)*.16,-t*(.62-.08*f))+f*7.3; vec2 id=floor(q); float h=rnd(id+f*3.), h2=fract(h*57.), r=.022+.050*h2*h2; vec2 o2=fract(q)-.5-vec2(h-.5+sin(t*.9+h*40.)*.10,h2-.5)*.72; float soft=max(w*s,.012); a=max(a,smoothstep(r*1.5+soft,r*.2,length(o2*vec2(1.,1.+.35*sin(t+h*30.))))*(.85-.15*f)*step(.12,h)*min(1.,r/soft*1.6)); }
    else { vec2 q=vec2(at.x+at.y*.22,at.y)*vec2(3.1,.62)*s; float col=floor(q.x), h=rnd(vec2(col,f)); q.y-=t*(5.2+2.*h)+h*9.; float h2=rnd(vec2(col,floor(q.y)+f*9.)); vec2 z=vec2(fract(q.x)-.5-(h2-.5)*.6,fract(q.y)); a=max(a,smoothstep(.045+w*2.*s,.0,abs(z.x))*smoothstep(.35,.95,z.y)*smoothstep(1.,.95,z.y)*step(.45,h2)*.38);
      vec2 p=at*(.9+f*.5)+f*4.1, id=floor(p); float n=floor(t*1.4+rnd(id+f)), h3=rnd(id+n*.37), life=fract(t*1.4+rnd(id+f)); vec2 d=fract(p)-.5-vec2(h3-.5,fract(h3*31.)-.5)*.6; a=max(a,smoothstep(.022+w,.0,abs(length(d)-life*.16))*(1.-life)*step(.5,h3)*.42); c=vec3(.74,.82,.90); } }
  a*=k; c=shine(c,at); o=vec4(c*a,a); }`;
