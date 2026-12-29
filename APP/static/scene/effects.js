// Living areas. Each area is its true shape: the distance to the edge (squares, negative inside) drives the look, so a
// circle is a circle. `under` lies on the ground beneath the creatures, `over` drifts above them. Colours are premultiplied;
// alpha 0 adds light.
import {LIT, ROOFED} from "./bake.js";
export const AREA_V = `#version 300 es
precision highp float;
in vec2 corner; out vec2 at; uniform vec4 uBox; uniform vec4 uView;
void main(){ at=mix(uBox.xy,uBox.zw,corner); vec2 c=(at-uView.xy)*uView.zw; gl_Position=vec4(c.x*2.-1.,1.-c.y*2.,0.,1.); }`;

const HEAD = `#version 300 es
precision highp float;
in vec2 at; out vec4 o;
uniform sampler2D uScene, uNoise, uOut; uniform vec2 uSize; uniform float uTime, uSeed, uShow; uniform int uKind;
uniform vec4 uA, uB; uniform vec4 uOutBox; uniform vec3 uTone, uDeep; uniform vec4 uK; uniform float uSelf, uAbove; uniform sampler2D uHigh, uCrown; uniform vec4 uGrow;
${LIT}
// the noise repeats every 1, so an angle reads it a whole number of times around (N*.15915); anything else tears where the circle closes
float n(vec2 p){ return texture(uNoise,p).r; } float n2(vec2 p){ return texture(uNoise,p).g; }
float sm(vec2 p){ return textureLod(uNoise,p,3.2).r; } float md(vec2 p){ return textureLod(uNoise,p,1.6).g; }   // the same noise without its fine grain
float cell(vec2 p){ return texture(uNoise,p).b; } float crack(vec2 p){ return texture(uNoise,p).a; }
vec3 ground(vec2 p){ vec3 c=shine(texture(uScene,p/uSize).rgb,p); return c*c; }
float fbm(vec2 p){ return n(p)*.6+n2(p*2.13+.37)*.28+n(p*4.7+.71)*.12; }
mat2 rot(float a){ float s=sin(a), c=cos(a); return mat2(c,s,-s,c); }
// uA = centre/origin x,y, direction x,y; uB = radius or length, half width, inner radius, height
float shape(vec2 p){ if(uKind==5) return texture(uOut,(p-uOutBox.xy)/uOutBox.zw).b*5.-2.; vec2 q=p-uA.xy, dir=uA.zw; float x=dot(q,dir), y=abs(dot(q,vec2(-dir.y,dir.x)));
  if(uKind==0) return length(q)-uB.x;
  if(uKind==1){ vec2 e=normalize(vec2(1.,.5)); float side=y*e.x-x*e.y; return max(length(q)-uB.x,x<0.?length(q):side); }
  if(uKind==2){ vec2 d=vec2(abs(x-uB.x*.5)-uB.x*.5,y-uB.y); return length(max(d,0.))+min(max(d.x,d.y),0.); }
  if(uKind==3){ vec2 d=abs(q)-uB.x; return length(max(d,0.))+min(max(d.x,d.y),0.); }
  return max(length(q)-uB.x,uB.z-length(q)); }
float barred(vec2 p){ return 2.-texture(uOut,(p-uOutBox.xy)/uOutBox.zw).r*5.; }   // depth inside squares a wall or a rule took out
float dist(vec2 p){ return max(shape(p),barred(p)); }
float hash(vec2 p){ return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453); }
// An area spreads from where it began and goes out in patches. uGrow = where it began x,y, its reach, how far it is (below 0: how much is left)
float grown(vec2 p){ float w=uGrow.w; return w>=1.?1.:w<0.?smoothstep(.0,.35,-w*1.5-sm(p*.45+uSeed)):smoothstep(.0,.9,w*(uGrow.z+1.6)-length(p-uGrow.xy)-sm(p*.33+uSeed)*1.4); }
// Rolling clouds: round puffs that swell, drift and fade, lit from the upper left. xy = tone and thickness.
vec2 puffs(vec2 p, float t, float size, float grain){
  vec2 w=(vec2(md(p*.21+t*.012),md(p*.21+vec2(.5,-t*.010)))-.5)*1.5*grain; float tone=0., sum=.0001, thick=0.;
  for(int l=0;l<2;l++){ float s=l==0?size:size*.52, fl=float(l); vec2 q=(p+w*(l==0?1.:.7))/s+fl*3.7+vec2(t*.035,-t*.022)*(1.+fl); vec2 c=floor(q);
    for(int y=-1;y<2;y++) for(int x=-1;x<2;x++){ vec2 id=c+vec2(x,y); float h=hash(id+uSeed), a=t*(.10+.12*h)+h*6.28, k=.80+.28*sin(a*1.3);
      vec2 o2=(q-id-.5-vec2(cos(a),sin(a))*.30)/k; float r=dot(o2,o2); if(r>1.) continue; float up=1.-r;
      float lit=.50-dot(o2,vec2(.62,.50))*.80+(h-.5)*.34+(l==0?-.02:.06), e=up*up*up*(l==0?1.:1.3); tone+=lit*e; sum+=e; thick+=e*(l==0?.95:.50); } }
  return vec2(clamp(tone/sum+(n(p*.42+w*.30)-.5)*.34*grain,0.,1.),min(thick,1.)); }
vec4 lay(vec4 a, vec4 b){ return b+a*(1.-b.a); }
`;
// Looks are worked out in straight light; the pictures are stored bent. What is added is what changes the ground.
// An area ends where a taller solid thing stands in it, and shows only on squares that are seen or remembered.
const TAIL = kind => `
uniform float uForge; // 0 printed, 1 body, 2 second art
void main(){ if(any(lessThan(at,vec2(0.)))||any(greaterThan(at,uSize))) discard; float keep=max(seen(at),texture(uOut,(at-uOutBox.xy)/uOutBox.zw).g)*uShow; if(uB.w<50.) keep*=1.-smoothstep(uB.w-.06,uB.w+.10,textureLod(uHigh,at/uSize,0.).r); if(keep>.004) keep*=grown(at); if(keep<.004) discard;
  float d=dist(at), t=uTime;
  if(uForge>0.){
    t*=.87+.26*fract(37.*uSeed);
    vec2 q=at-uA.xy; float spin=(uSeed<.5?-1.:1.)*t*.19;
    float trail=sm(rot(spin+length(q)*(.18+.28*fract(uSeed*7.)))*q*.10+uSeed);
    ${kind === "over" ? "keep*=.55;" : ""}
    if(uForge>1.){
      keep*=smoothstep(.0,-.5,d)*smoothstep(.435,.655,trail)*(.73+.18*fract(13.*uSeed));
      if(keep<.004) discard;
    }else keep*=.91+.09*smoothstep(.35,.67,trail);
  }
  vec4 c=${kind}(at,d,t)*keep;
  if(uForge>1. && uSelf<.5) c.rgb+=uTone*c.a*.38;
  if(uForge>0.) c.rgb*=1.+.16*cos(6.283*uSeed+vec3(0.,2.1,4.2));
  float a=clamp(c.a,0.,1.); vec3 r=max(c.rgb,0.); if(uSelf<.5&&a>.003){ vec3 k=r/a; r*=clamp(shine(vec3(.6),at)/.6,0.,2.); }
  vec3 b=${kind === "over" ? "vec3(.35)" : "shine(texture(uScene,at/uSize).rgb,at)"}*(1.-a);
  r=r/(1.+r*.10); o=vec4(sqrt(b*b+r)-b,a); }`;
// The true border: a fine bright line with a soft glow inside it. Over crowns it is drawn once more, over a house only as far as its roof lets one look in.
export const EDGE = HEAD + `uniform vec4 uEdge; ${ROOFED}
void main(){ if(any(lessThan(at,vec2(0.)))||any(greaterThan(at,uSize))) discard; float d=dist(at), w=max(fwidth(d),.012), keep=max(seen(at),texture(uOut,(at-uOutBox.xy)/uOutBox.zw).g); if(uB.w<50.) keep*=1.-smoothstep(uB.w-.06,uB.w+.10,textureLod(uHigh,at/uSize,0.).r); if(d>.3||d<-1.4) discard; keep*=grown(at)*(uGrow.w<0.?uGrow.w*uGrow.w:1.);
  float line=smoothstep(w*1.0+.012,.008,abs(d+.02)), glow=exp(min(d,0.)*3.6)*step(d,.0)*.20, dark=smoothstep(.13,.02,abs(d+.02))*.30; if(uAbove>.5) keep*=smoothstep(.05,.5,texture(uCrown,at/uSize).a)*(texture(uHouse,at/uSize).r>0.?1.-roofed(at):1.);
  if(barred(at)>shape(at)) keep*=.5;   // where a wall or a tree cuts it off, the border is quieter
  float a=max(line*.85,max(glow,dark))*uEdge.a*keep; vec3 c=uEdge.rgb*max(line*.85,glow)*uEdge.a*keep; o=vec4(c,a); }`;

// What stays on the ground when an area has gone or a blow has landed: painted once into the map's picture of marks.
// uMark = cover, rays (a blast), drops (thrown along uA.zw), grain
export const MARK = HEAD + `uniform vec4 uMark; uniform vec3 uStain;
void main(){ vec2 q=at-uA.xy; float r=length(q), R=max(uB.x,.3), a=0.;
  if(uMark.z>0.){ a=smoothstep(R*.55,R*.30,r+(n(at*1.1+uSeed)-.5)*.5*R); for(int i=0;i<16;i++){ float f=float(i), h=hash(vec2(f,uSeed)), h2=fract(h*37.), far=(.25+1.05*h2)*R*1.25, w=(.11-.065*h2)*sqrt(R); vec2 u=rot((h-.5)*2.1)*uA.zw, z=vec2(dot(q,u)-far,dot(q,vec2(-u.y,u.x))); a=max(a,smoothstep(1.1,.65,length(z/vec2(w*(1.+1.8*h2),w)))); } }
  else if(uMark.y>0.){ float e=.35+1.15*n(vec2(atan(q.y,q.x)*.4775,uSeed))-r/R+(n(at*.9+uSeed)-.5)*.8; a=smoothstep(.0,.75,e); }
  else { float e=-dist(at)+(sm(at*.30+uSeed)-.5)*1.1+(n(at*.8+uSeed)-.5)*.5; a=smoothstep(-.30,1.0,e)*(.35+.65*smoothstep(.32,.60,md(at*.19+uSeed)*.6+sm(at*.11+uSeed)*.4)); }
  a=clamp(a*mix(1.,smoothstep(.38,.62,n(at*1.9+uSeed)),uMark.w)*uMark.x*(1.-.75*smoothstep(.25,.9,textureLod(uHigh,at/uSize,0.).r)),0.,1.); o=vec4(uStain*a,a); }`;   // what stands tall stays clean

export const LOOKS = {
  fire: {reach: 3.2, under: `
    vec3 flame(float h){ vec3 c=mix(vec3(.30,.014,.0),vec3(1.15,.15,.008),smoothstep(.0,.36,h)); c=mix(c,vec3(2.1,.70,.07),smoothstep(.32,.68,h)); return mix(c,vec3(2.8,1.9,.75),smoothstep(.70,1.05,h)); }
    // tongues of flame that rise, thin out and are born again, in three sizes
    float tongues(vec2 p, float t, float edge){ float sum=0.; vec2 w=vec2(n(p*.30+vec2(0.,t*.30))-.5,n(p*.30+vec2(.5,t*.24))-.5);
      for(int l=0;l<3;l++){ float fl=float(l), s=l==0?1.15:l==1?.74:.46; vec2 q=(p+w*(.95-.18*fl))/s+vec2(fl*5.3,fl*2.1); vec2 c=floor(q);
        for(int y=-1;y<2;y++) for(int x=-1;x<2;x++){ vec2 id=c+vec2(x,y); float h=hash(id+fl*9.+uSeed), life=fract(t*(.62+.55*h)+h*13.), k=smoothstep(0.,.22,life)*smoothstep(1.,.45,life);
          vec2 o2=q-id-vec2(.5+(fract(h*17.)-.5)*.7,.95-life*.75+(fract(h*31.)-.5)*.5); float up=clamp(-o2.y*.9+.35,0.,1.3);
          float wide=mix(.44,.05,min(up,1.))*(.75+.5*k); float v=smoothstep(1.,.0,abs(o2.x)/wide)*smoothstep(.52,.10,o2.y)*smoothstep(1.05,.15,-o2.y); sum+=v*k*(l==0?.72:l==1?.60:.50); } }
      return sum; }
    vec4 under(vec2 p, float d, float t){
      float flick=.90+.10*sin(t*9.+uSeed*9.)*sin(t*5.3); if(d>.7) return vec4(ground(p)*vec3(2.0,.68,.17)*1.05*exp(-d*1.05)*flick,0.);
      float edge=-d+(sm(p*.24+uSeed)-.5)*.9+(n(p*.5)-.5)*.35, char_=smoothstep(-.30,.30,edge);
      float seam=smoothstep(.17,.0,crack(p*.30+.1))*smoothstep(.40,.62,n(p*.23+t*.015));
      vec4 c=vec4(dot(ground(p),vec3(.4,.5,.1))*vec3(.26,.18,.14)+vec3(1.4,.22,.02)*seam*(.6+.4*sin(t*2.+sm(p*.5)*20.)),1.)*char_*.90;
      float inner=smoothstep(-.20,.45,edge), rim=exp(-pow((edge-.35)*1.6,2.))*.16;
      c.rgb+=vec3(.60,.12,.012)*smoothstep(.30,.72,n(p*.20+vec2(0,t*.06)))*inner*flick*.75;
      float heat=(tongues(p,t,edge)*.92+rim+(n(p*.9+vec2(0,t*.8))-.5)*.30)*inner, al=smoothstep(.10,.50,heat);
      c=lay(c,vec4(flame(heat)*al*flick,al*.90));
      c.rgb+=ground(p)*vec3(2.0,.68,.17)*(1.-char_)*1.05*exp(-max(d,0.)*1.05)*flick; return c; }`,
    over: `vec4 over(vec2 p, float d, float t){ if(d>.6) return vec4(0.);
      float edge=-d+(sm(p*.24+uSeed)-.5)*.9, h=tongues(p+vec2(.7,.5),t*1.1+4.,edge)*smoothstep(-.1,.5,edge); h*=smoothstep(.55,1.05,h); vec4 c=vec4(flame(h)*h*.5,h*.32);
      vec2 g=p*1.9+vec2(sin(t+p.y*2.)*.12,t*1.1); vec2 id=floor(g), w=fract(g)-.5; float s=hash(id);
      float sp=smoothstep(.075,.0,length(w-vec2(s-.5,fract(s*7.)-.5)*.6))*step(.78,s)*smoothstep(-.6,.3,edge)*(.5+.5*sin(t*11.+s*40.));
      c.rgb+=vec3(2.6,1.0,.2)*sp; return c; }`},
  cloud: {reach: 1.2, under: `
    vec4 cloud(vec2 p, float d, float t, float size){ vec2 k=puffs(p,t,size,1.); float e=-d+(k.y-.55)*1.25*smoothstep(3.,.0,abs(d))+(sm(p*.2+t*.01)-.5)*.6; if(e<-.4) return vec4(0.);
      float al=smoothstep(-.38,.75,e)*mix(.88,.99,k.y); float lit=clamp(k.x*.92+.04,0.,1.);
      vec3 col=mix(uDeep,uTone,pow(lit,2.1)); al*=uK.x; col*=.86+.35*smoothstep(1.6,-.4,e); return vec4(col*al,al); }
    vec4 under(vec2 p, float d, float t){ float sh=smoothstep(.7,-.9,shape(p-vec2(.5,.42)))*.46*uK.x; return lay(vec4(0,0,0,sh),cloud(p,d,t,1.75)); }`,
    over: `vec4 over(vec2 p, float d, float t){ return cloud(p+vec2(.3,.2),d+.2,t*1.2+20.,1.4)*smoothstep(.40,.75,sm(p*.13+vec2(t*.02,.3)))*.72; }`},
  ice: {reach: .8, under: `
    vec4 under(vec2 p, float d, float t){
      vec2 w=vec2(n(p*.4),n(p*.4+.4))-.5; float shard=crack(p*.30+w*.06), plate=cell(p*.13+w*.05), big=crack(p*.13+w*.05), mid=crack(p*.31+w*.10+.3);
      float e=-d+(cell(p*.36+.2)-.5)*.42+(cell(p*.9+.6)-.5)*.16+(md(p*.4)-.5)*.2-.05; if(e<-.9) return vec4(0.);
      float hoar=smoothstep(-.85,.05,e)*(1.-smoothstep(-.02,.06,e)), fern=smoothstep(.10,.0,crack(p*.62+w*.1))*.8+smoothstep(.42,.70,n(p*2.1))*.7; vec4 rime=vec4(vec3(.62,.76,.86),1.)*hoar*hoar*clamp(fern,0.,1.)*.75;
      float m=smoothstep(-.03,.07,e), line=max(smoothstep(.040,.0,big),smoothstep(.030,.0,mid)*.55*smoothstep(.45,.6,sm(p*.2)));
      float swell=sm(p*.16)*.6+md(p*.33)*.4, lean=(sm(p*.16+vec2(.02,.018))-sm(p*.16-vec2(.02,.018)))*7.+(md(p*.4+vec2(.02,.018))-md(p*.4-vec2(.02,.018)))*2.2;
      vec3 bed=ground(p+w*.25); float lum=dot(bed,vec3(.3,.6,.1));
      vec3 ice=mix(bed*vec3(.40,.70,.85),vec3(.13,.36,.50),.62)+lum*.16; ice*=.80+.50*plate; ice+=vec3(.42,.62,.74)*clamp(lean,-.22,.9)*.55;
      float frost=smoothstep(.50,.72,swell+smoothstep(.85,.0,e)*.34+(n(p*1.1)-.5)*.30); ice=mix(ice,vec3(.60,.77,.88),frost*.72);
      ice-=smoothstep(.055,.0,crack(p*.13+w*.05-vec2(.007,.007)))*.16; ice=mix(ice,vec3(.92,1.02,1.08),line*.80);
      vec2 s=p*3.1, id=floor(s); float r=hash(id), tw=smoothstep(.09,.0,length(fract(s)-.5-vec2(r-.5,fract(r*9.)-.5)*.7))*step(.74,r)*pow(.5+.5*sin(t*1.6+r*60.),8.);
      ice+=vec3(1.6,2.,2.2)*tw+vec3(.30,.42,.48)*smoothstep(.16,.02,abs(e-.07)); ice=max(ice,0.);
      float a=m*mix(.86,.98,max(frost,line)); return lay(lay(rime,vec4(0,0,0,smoothstep(-.12,.03,e)*.30)),vec4(ice*uTone*a,a)); }`,
    over: `vec4 over(vec2 p, float d, float t){ float e=-d+(sm(p*.3)-.5)*.6; if(e<-.1) return vec4(0.);
      float a=smoothstep(.50,.80,sm(p*.12-uA.zw*t*.035)*.6+md(p*.22-uA.zw*t*.07)*.45)*smoothstep(-.1,.9,e)*.42; return vec4(vec3(.66,.82,.92)*a,a); }`},
  lightning: {reach: 2.6, under: `
    // one stroke along the line, new eleven times a second: big bends, smaller ones on them, a hot core in a soft glow
    vec3 bolt(vec2 q, float k, float t){ float c=t*9.+k*3.7, s=floor(c), f=fract(c), L=uB.x; vec2 r=fract(sin(vec2(s*12.9+k*7.,s*4.1+k*31.))*4375.5);
      float env=smoothstep(-.1,1.2,q.x)*smoothstep(L+.1,L-1.2,q.x), x=q.x;
      float y=((sm(vec2(x*.075+r.x,r.y))-.5)*3.4+(sm(vec2(x*.21+r.y,r.x))-.5)*1.7+(md(vec2(x*.42+r.x,r.x))-.5)*.75)*uB.y*(.35+.65*env)+(r.y-.5)*uB.y*.7; y=clamp(y,-uB.y*.9,uB.y*.9);
      float w=abs(q.y-y), on=(1.-f*.65)*smoothstep(-.35,.15,x)*smoothstep(L+.35,L-.15,x);
      float bx=x-r.x*L, side=sign(r.y-.5), yb=y+side*max(bx,0.)*(.42+.3*(sm(vec2(x*.3,r.x))-.3)), fork=abs(q.y-yb), fo=step(0.,bx)*smoothstep(1.6,.2,bx)*step(abs(yb),uB.y);
      float core=smoothstep(.060,.012,w)+smoothstep(.032,.004,fork)*fo*.8, glow=.030/(w*w+.030)+.010/(fork*fork+.014)*fo*.6;
      return (vec3(1.7,1.9,2.3)*core*1.5+vec3(.22,.38,1.45)*glow*.95)*on; }
    // in a round or square field: strokes that jump between two places, some from the sky with a bright foot
    vec3 arcs(vec2 p, float t){ vec3 sum=vec3(0.); vec2 q=(p-uA.xy); for(int i=0;i<4;i++){ float f=float(i), c=t*(5.+f)+f*3.7, s=floor(c), k=1.-fract(c); vec4 h=fract(sin(vec4(s*12.9+f,s*4.1+f*3.,s*7.7+f*5.,s*2.3+f*9.))*4375.5);
        vec2 a=(h.xy-.5)*1.7*uB.x, b=a+normalize(h.zw-.5+.001)*(1.2+uB.x*.6)*(.5+h.z), ab=b-a; float L=length(ab); vec2 u=ab/L, r=q-a; float x=dot(r,u), y=dot(r,vec2(-u.y,u.x)); float env=smoothstep(0.,.4,x)*smoothstep(L,L-.4,x);
        y-=((sm(vec2(x*.16+h.x,h.y))-.5)*2.2+(md(vec2(x*.45+h.y,h.x))-.5)*.8)*env; float w=length(vec2(y,max(max(-x,x-L),0.))); sum+=(vec3(1.7,1.9,2.3)*smoothstep(.055,.01,w)*1.4+vec3(.22,.38,1.45)*.026/(w*w+.028)*.8+vec3(.5,.7,1.8)*exp(-dot(r,r)*9.)*.8)*k*step(.25,h.w); } return sum; }
    vec4 under(vec2 p, float d, float t){ vec2 q=p-uA.xy; q=vec2(dot(q,uA.zw),dot(q,vec2(-uA.w,uA.z)));
      float fl=.70+.30*fract(sin(floor(t*9.))*437.5); vec4 c=vec4(ground(p)*vec3(.6,.85,2.1)*1.35*exp(-max(d,0.)*1.35)*fl,0.); if(d>.6) return c;
      float e=-d+(sm(p*.4)-.5)*.5+(md(p*.8)-.5)*.2, in_=smoothstep(-.22,.35,e); c*=1.-in_; float line=uKind==2?1.:0.; c=lay(c,vec4(ground(p)*vec3(.30,.34,.55)*in_*.72,in_*.72));
      float haze=smoothstep(.30,.80,sm(p*.22+vec2(t*.10,t*.05))*.6+md(p*.35-vec2(t*.13,0.))*.4)*in_; c=lay(c,vec4(vec3(.16,.22,.75)*haze*.55,haze*.42));
      c.rgb+=vec3(.16,.26,.95)*exp(-pow((e-.05)*5.5,2.))*(.35+.9*sm(p*.35+t*.35));
      c.rgb+=line>.5?bolt(q,1.,t)+bolt(q,2.,t*.83)*.8+bolt(q,3.,t*1.13)*.55:arcs(p,t)*smoothstep(-.1,.25,e); return c; }`,
    over: `vec4 over(vec2 p, float d, float t){ if(d>.6||uKind!=2) return vec4(0.); vec2 q=p-uA.xy; q=vec2(dot(q,uA.zw),dot(q,vec2(-uA.w,uA.z))); return vec4(bolt(q,5.,t*.9)*step(.52,fract(sin(floor(t*6.)*3.1)*97.)),0.); }`},
  poison: {reach: 1.0, under: `
    vec4 fumes(vec2 p, float d, float t, float size){ vec2 k=puffs(p,t*.8,size,1.25); float e=-d+(k.y-.55)*1.1*smoothstep(3.,.0,abs(d))+(sm(p*.2)-.5)*.7; if(e<-.4) return vec4(0.);
      float al=smoothstep(-.35,1.0,e)*mix(.62,.94,k.y), l=clamp(k.x,0.,1.); vec3 col=mix(uDeep,uTone*.32,smoothstep(.10,.62,l)); col=mix(col,uTone,smoothstep(.58,1.,l)*.85);
      col=mix(col,vec3(.075,.022,.085),smoothstep(.55,.32,sm(p*.13+t*.006))*.55); return vec4(col*al,al); }
    vec4 under(vec2 p, float d, float t){ vec4 c=fumes(p,d,t,1.6);
      for(int l=0;l<2;l++){ float fl=float(l), z=l==0?.85:2.3; vec2 g=p*z+fl*4.3+(vec2(sm(p*.15),sm(p*.15+.5))-.5)*1.6; vec2 id=floor(g); float s=hash(id+fl*7.), life=fract(t*(.09+s*.22)+s*7.); if(s<(l==0?.62:.55)) continue;
        vec2 o2=fract(g)-.5-vec2(fract(s*41.)-.5,fract(s*13.)-.5)*.55; float a=atan(o2.y,o2.x), wob=1.+.10*sin(a*2.+t*3.+s*30.)+.06*sin(a*3.-t*2.3+s*9.), R=(.10+.24*fract(s*57.))*smoothstep(0.,.75,life)*wob+.001, r=length(o2)/R, up=smoothstep(.1,.7,-d), on=smoothstep(.95,.91,life)*up, pop=smoothstep(.91,.94,life)*smoothstep(1.,.95,life)*up;
        c=lay(c,vec4(mix(vec3(.05,.13,.02),vec3(.16,.30,.05),r*r),.62)*smoothstep(1.02,.93,r)*on);
        c.rgb+=(vec3(.30,.50,.10)*smoothstep(.22,.0,abs(r-.88))*(.5+.5*sin(a-2.4))+vec3(.9,1.1,.6)*smoothstep(.26,.0,length(o2/R+vec2(.38,.42))))*on+vec3(.40,.60,.15)*smoothstep(.16,.0,abs(r-1.25))*pop*step(.5,fract(a*1.6+s*9.)); }
      return c; }`,
    over: `vec4 over(vec2 p, float d, float t){ return fumes(p+.4,d+.2,t*1.3+11.,1.3)*smoothstep(.42,.72,sm(p*.12+vec2(t*.018,.1)))*.62; }`},
  darkness: {reach: 1.6, under: `
    vec4 murk(vec2 p, float d, float t){ vec2 q=p-uA.xy; float L=length(q); vec2 s=rot(L*.42-t*.06)*q;
      float a=sm(s*.10+uSeed+t*.004), b=sm(s*.22+vec2(t*.012,a*.4)), c=md(s*.30+vec2(-t*.01,b*.5)), arm=sm(rot(L*.55-t*.10)*q*.17+.3);
      float e=-d+(arm-.5)*2.6*smoothstep(1.9,.0,abs(d))+(b-.5)*.7, k=smoothstep(-.45,.55,e), wisp=.5+(b-.5)*1.4+(c-.5)*1.1;
      vec3 col=mix(vec3(.0015,.001,.004),vec3(.040,.018,.085),smoothstep(.45,.95,wisp)); col+=vec3(.12,.045,.27)*smoothstep(.62,1.05,wisp)*smoothstep(2.2,.1,e)*uK.x;
      k*=mix(.86,.985,smoothstep(0.,1.1,e))*uK.x; return vec4(col*k,k); }
    vec4 under(vec2 p, float d, float t){ return murk(p,d,t); }`,
    over: `vec4 over(vec2 p, float d, float t){ vec4 c=murk(p,d+.25,t*1.2+9.)*(.34+.34*smoothstep(.35,.7,sm(p*.12+t*.012)))*uK.z; if(uK.y>.0&&d<.4){ float v=0.; for(int i=0;i<3;i++){ float f=float(i); vec2 q=rot(f*2.1+uSeed*6.)*(p-uA.xy)*.55+vec2(sin(t*.5+f),t*.05); float x=abs(q.y-sin(q.x*1.6+t*.7+f*2.)*.45-(md(q*.2+t*.02)-.5)*1.2); v=max(v,smoothstep(.16,.02,x)*smoothstep(.35,.6,sm(p*.17+f*.3+t*.01))); } c=lay(c,vec4(vec3(.004,.002,.010),1.)*v*uK.y*smoothstep(.2,-.5,d)); } return c; }`},
  // Water, mud, blood, wax: a pool with depth, slow swells and a wet rim. uK = swell, gloss, cover, bubbles
  liquid: {reach: 1.0, under: `
    vec4 under(vec2 p, float d, float t){ vec2 w=vec2(md(p*.23+t*.010),md(p*.23+vec2(.5,-t*.012)))-.5; float e=-d+(sm(p*.26+uSeed)-.5)*.75+(md(p*.6)-.5)*.22; if(e<-.35) return vec4(0.);
      float in_=smoothstep(-.03,.06,e), deep=smoothstep(.0,1.1,e); vec2 q=p*.30+w*.35+vec2(t*.012,t*.008)*uK.x, h=vec2(.016,0.);
      vec2 g=vec2(sm(q+h)-sm(q-h),sm(q+h.yx)-sm(q-h.yx))*2.+vec2(md(q*2.3+h+t*.02*uK.x)-md(q*2.3-h+t*.02*uK.x),md(q*2.3+h.yx)-md(q*2.3-h.yx))*.9; float slope=-dot(g,vec2(.78,.63));
      vec3 bed=ground(p+g*.35)*mix(vec3(.75),uTone*2.,.35), c=mix(bed,mix(uTone,uDeep,deep),uK.z*mix(.55,1.,deep)); c*=1.+slope*1.5; c+=vec3(.55,.62,.66)*(smoothstep(.10,.32,slope)*.30+smoothstep(.26,.40,slope)*.75)*uK.y;
      c+=vec3(.5,.55,.6)*smoothstep(.05,.0,abs(e-.05))*uK.y*.5; vec4 o_=lay(vec4(uDeep*.4,.55)*smoothstep(-.33,.0,e),vec4(c,1.)*in_);
      if(uK.w>0.){ vec2 b=p*1.5+w*.6; vec2 id=floor(b); float s=hash(id), life=fract(t*(.12+s*.16)+s*9.), R=(.10+.20*fract(s*37.))*smoothstep(0.,.8,life)+.001, r=length(fract(b)-.5-vec2(fract(s*41.)-.5,fract(s*13.)-.5)*.5)/R; o_.rgb=mix(o_.rgb,uTone*1.5,smoothstep(.2,.0,abs(r-.9))*step(.6,s)*smoothstep(1.,.93,life)*uK.w*smoothstep(.1,.5,e)); }
      return o_; }`,
    over: `vec4 over(vec2 p, float d, float t){ return vec4(0.); }`},
  lava: {reach: 2.2, under: `
    vec4 under(vec2 p, float d, float t){ vec2 w=vec2(sm(p*.17+t*.006),sm(p*.17+vec2(.5,-t*.007)))-.5; float e=-d+(sm(p*.26+uSeed)-.5)*.7+(md(p*.6)-.5)*.2, pulse=.88+.12*sin(t*1.3+sm(p*.2)*14.);
      if(d>.5) return vec4(ground(p)*vec3(2.2,.62,.12)*.9*exp(-d*1.4)*pulse,0.); float in_=smoothstep(-.08,.06,e); vec2 q=p*.135+w*.55+vec2(t*.0035,t*.0022); float gap=crack(q), gap2=crack(q*2.3+.4), crust=smoothstep(.045,.16,gap)*mix(1.,smoothstep(.02,.12,gap2),.55)*smoothstep(.02,.35,e+.12);
      float rough=n(p*.55+w); vec3 rock=vec3(.030,.022,.020)+vec3(.075,.060,.052)*smoothstep(.45,.75,rough); vec3 hot=mix(vec3(1.0,.10,.004),vec3(2.7,1.15,.16),smoothstep(.5,.0,gap*3.+(rough-.5)*.7));
      vec3 c=mix(hot*pulse,rock+vec3(.55,.05,.002)*smoothstep(.30,.10,gap)*.8,crust); vec4 o_=vec4(c,1.)*in_; o_.rgb+=ground(p)*vec3(2.2,.62,.12)*.9*exp(-max(d,0.)*1.4)*pulse*(1.-in_); return o_; }`,
    over: `vec4 over(vec2 p, float d, float t){ if(d>.2) return vec4(0.); vec2 g=p*1.5+vec2(sin(t*.8+p.y*2.)*.15,t*.7); vec2 id=floor(g); float s=hash(id); return vec4(vec3(2.4,.75,.10)*smoothstep(.06,.0,length(fract(g)-.5-vec2(s-.5,fract(s*7.)-.5)*.6))*step(.84,s)*(.5+.5*sin(t*7.+s*40.)),0.); }`},
  // Changed ground: rubble, sand, thorn soil, graves, broken and scorched ground. uK = cover, cracks, bowl, mist
  earth: {reach: .8, under: `
    vec4 under(vec2 p, float d, float t){ vec2 w=vec2(n(p*.4),n(p*.4+.4))-.5; float e=-d+(sm(p*.30+uSeed)-.5)*1.0+(n(p*.7)-.5)*.40; if(e<-.45) return vec4(0.); float in_=smoothstep(-.30,.30,e), f=n(p*.55+w*.2), lean=(md(p*.55+vec2(.013,.011))-md(p*.55-vec2(.013,.011)))*2.6+(n(p*1.3+vec2(.006))-n(p*1.3-vec2(.006)))*.14;
      vec3 b=ground(p); float lum=dot(b,vec3(.3,.6,.1)); vec3 c=mix(b,mix(uDeep,uTone,clamp(f*1.1+lean,0.,1.))*(.60+lum*1.1),uK.x*smoothstep(.25,.55,f+in_*.35)); c*=1.+lean*.3;
      if(uK.y>0.){ vec2 q=p*.24+w*.07; float g=crack(q), hi=crack(q-vec2(.012,.012)); float gap=smoothstep(.075*uK.y,.015,g)*smoothstep(-.1,.5,e); c=mix(c,c*vec3(.13,.11,.10),gap); c+=c*smoothstep(.05,.0,hi)*(1.-gap)*.55; float g2=smoothstep(.035,.0,crack(p*.55+w*.12))*.5*uK.y; c*=1.-g2*.6; }
      if(uK.z>0.){ vec2 q=(p-uA.xy)/max(uB.x,.5); float r=length(q)+(sm(p*.3)-.5)*.25; float s=smoothstep(.2,.75,r)*smoothstep(1.08,.80,r); c*=1.+dot(normalize(q+.001),vec2(.78,.63))*s*1.0*uK.z-uK.z*.45*smoothstep(.7,.0,r); }
      return vec4(c,1.)*in_; }`,
    over: `vec4 over(vec2 p, float d, float t){ if(uK.w<=0.) return vec4(0.); float a=smoothstep(.48,.80,sm(p*.13+vec2(t*.010,t*.006))*.6+md(p*.24-vec2(t*.016,0.))*.45)*smoothstep(.2,-.9,d)*uK.w; return vec4(uTone*a,a); }`},
  // Forces without a body: soft light in the ground. uK = drawing (0 wisps, 1 rays, 2 signs, 3 stars, 4 waves, 5 shifting colours), strength, darkening
  qi: {reach: 1.4, under: `
    vec4 under(vec2 p, float d, float t){ vec2 q=p-uA.xy; float R=max(uB.x,1.), r=length(q), a=atan(q.y,q.x), e=-d, in_=smoothstep(-.05,.25,e); int k=int(uK.x+.5); vec3 c=ground(p)*uTone*exp(-max(d,0.)*2.2)*.9; if(d>.6) return vec4(c*uK.y,0.);
      float fog=smoothstep(.35,.80,sm(p*.16+vec2(t*.013,uSeed))*.6+md(p*.27-vec2(t*.017,t*.01))*.45), v=fog*(k==0?.42:k==1?.22:k==2?.10:.40), rim=exp(-pow((e-.10)*3.2,2.))*.55; vec3 tone=uTone;
      if(k==0){ for(int i=0;i<3;i++){ float f=float(i); vec2 s=rot(2.2*(1.-exp(-r*.14))-t*(.10+.03*f)+f*2.1)*q; v+=smoothstep(.10,.0,abs(sm(s*.11+f*.31+vec2(t*.006))-.5))*.42; } }
      if(k==1){ float ray=md(vec2(a*.95493,t*.025+uSeed))*.6+sm(vec2(a*2.54648,-t*.02))*.5; v+=smoothstep(.45,.85,ray)*.9*smoothstep(R,.2*R,r)+exp(-r*r*.5)*.8; }
      if(k==2){ for(int i=0;i<2;i++){ float f=float(i), rad=R*(i==0?.86:.52), dir=i==0?1.:-1., wide=i==0?.62:.5, N=floor(6.283*rad/.72), u=(a+dir*t*.07)/6.28318*N, id=mod(floor(u),N); vec2 g=vec2(fract(u)-.5,(r-rad)/wide); float h=hash(vec2(id,f*7.)), h2=fract(h*17.), s=0.;
          s=max(s,smoothstep(.055,.02,abs(g.x-(h-.5)*.2))*step(abs(g.y),.32)); s=max(s,smoothstep(.07,.02,abs(g.y-(h2-.5)*.4+g.x*(h-.5)))*step(abs(g.x),.30)); s=max(s,smoothstep(.07,.02,abs(g.y+.27*sign(h-.5)))*step(abs(g.x),.22)*step(.3,h2)); s=max(s,smoothstep(.06,.02,abs(length(g-vec2(0.,(h2-.5)*.3))-.16))*step(.6,h));
          v+=s*(1.7+.7*sin(t*1.4+h*20.)); v+=smoothstep(.040,.008,abs(abs(r-rad)-wide*.55))*1.5; } v+=smoothstep(.05,.01,abs(r-R*.30))*.9; }
      if(k==3){ v*=.5; for(int l=0;l<2;l++){ vec2 g=p*(l==0?1.1:2.6)+float(l)*3.1; vec2 id=floor(g); float h=hash(id), s=length(fract(g)-.5-vec2(h-.5,fract(h*9.)-.5)*.7); v+=step(.45,h)*(smoothstep(.05,.0,s)*2.6+.0035/(s*s+.004))*(.35+.65*pow(.5+.5*sin(t*(1.+h)+h*50.),2.)); } }
      if(k==4){ float z=r*1.55-t*1.15; v=v*.35+pow(.5+.5*sin(z*6.283*.5),7.)*.85*smoothstep(R,.0,r)+pow(.5+.5*sin(z*3.14159+a*0.+1.2),16.)*.4; }
      if(k==5){ float z=sm(p*.14+t*.010)*7.+md(p*.25-t*.008)*3.; tone=mix(uTone,.5+.5*cos(z+vec3(0.,2.1,4.2)),.62); v=v*.7+smoothstep(.35,.0,abs(fract(z*.5)-.5))*.6; }
      vec4 o_=vec4(ground(p)*(1.-uK.z),1.)*in_*step(.01,uK.z)*uK.z; o_.rgb+=c*(1.-in_)*uK.y; o_.rgb+=tone*(v+rim+.04)*in_*uK.y; return o_; }`,
    over: `vec4 over(vec2 p, float d, float t){ if(d>.1) return vec4(0.); vec2 g=p*1.05+vec2(sin(t*.6+p.y)*.2,t*.28); vec2 id=floor(g); float s=hash(id), r=length(fract(g)-.5-vec2(s-.5,fract(s*7.)-.5)*.6); return vec4(uTone*(smoothstep(.05,.0,r)*2.2+.0016/(r*r+.004))*step(.72,s)*(.5+.5*sin(t*2.+s*40.))*uK.y*smoothstep(.1,-.4,d),0.); }`},
  wind: {reach: .8, under: `
    float gust(vec2 p, float t){ vec2 q=p-uA.xy; bool round_=uKind==0||uKind==4||uKind>4||uKind==3; float x, y; if(round_){ float r=length(q); x=atan(q.y,q.x)*3.1831-t*1.6+r*.5; y=r; } else { x=dot(q,uA.zw)*1.6-t*5.; y=dot(q,vec2(-uA.w,uA.z)); }
      float v=0.; for(int l=0;l<3;l++){ float f=float(l), z=(l==0?1.1:l==1?2.0:3.4); float row=y*z+(sm(vec2(x*.05,f*.3))-.5)*2.4, id=floor(row), h=hash(vec2(id,f*5.+uSeed)); float s=sm(vec2(x*.05*floor(1.+h*2.)+h*7.,h)); v+=smoothstep(.52,.74,s)*smoothstep(.5,.05,abs(fract(row)-.5))*(l==0?.5:.4); } return v; }
    vec4 under(vec2 p, float d, float t){ float in_=smoothstep(.25,-.55,d); if(in_<=0.) return vec4(0.); float g=gust(p,t), veil_=smoothstep(.35,.8,sm(p*.18+vec2(t*.05,0.)))*.14; vec4 c=vec4(0.,0.,0.,.07*in_); return lay(c,vec4(uTone,1.)*clamp(g*.62+veil_,0.,.9)*in_); }`,
    over: `vec4 over(vec2 p, float d, float t){ float g=gust(p+.4,t*1.15+5.); vec2 q=p*.9+uA.zw*0.; vec4 c=vec4(uTone,1.)*g*.34*smoothstep(.1,-.6,d); vec2 id=floor(q-vec2(t*1.4,t*.5)); float s=hash(id); vec2 o2=fract(q-vec2(t*1.4,t*.5))-.5-vec2(s-.5,fract(s*9.)-.5)*.6; float a=t*3.+s*9.; o2=rot(a)*o2; return lay(c,vec4(uDeep,1.)*smoothstep(1.,.7,length(o2/vec2(.10,.05)))*step(.86,s)*smoothstep(.0,-.5,d)*.9); }`},
  web: {reach: .4, under: `
    vec4 under(vec2 p, float d, float t){ vec2 w=vec2(sm(p*.2),sm(p*.2+.5))-.5; float in_=smoothstep(.12,-.30,d); if(in_<=0.) return vec4(0.); float v=0.; for(int l=0;l<2;l++){ vec2 g=p*(l==0?.38:.62)+w*.7+float(l)*3.3, id=floor(g); vec2 q=fract(g)-.5; float h=hash(id), r=length(q), a=atan(q.y,q.x)+h*6.; float spoke=abs(fract(a/6.283*11.)-.5)*6.283/11.*r, sag=r+.018*cos(fract(a/6.283*11.)*6.283), ring=abs(fract(sag*13.)-.5)/13.; v=max(v,max(smoothstep(.013,.004,spoke),smoothstep(.010,.002,ring)*.75)*smoothstep(.62,.40,r)*(l==0?1.:.7)); }
      v=max(v,smoothstep(.016,.003,crack(p*.17+w*.2))*.9); float mat_=smoothstep(.55,.85,sm(p*.3))*.22; float glint=smoothstep(.7,.8,n(p*1.7))*v; float a=clamp(v*.80+mat_,0.,.95)*in_; return lay(vec4(0.,0.,0.,.18*in_),vec4(uTone*(.75+glint)*a,a)); }`,
    over: `vec4 over(vec2 p, float d, float t){ return vec4(0.); }`},
  // Where a power would land: a clear wash, stronger towards the rim.
  aim: {reach: .5, under: `
    vec4 under(vec2 p, float d, float t){ float a=smoothstep(.03,-.04,d)*(.17+.20*smoothstep(-1.1,0.,d)+.04*sin(t*3.)); return vec4(uTone*a,a); }`,
    over: `vec4 over(vec2 p, float d, float t){ return vec4(0.); }`},
};
export const program = (look, side) => HEAD + (side === "over" ? shared(LOOKS[look].under) : "") + LOOKS[look][side] + TAIL(side);
// helper functions written next to `under` serve `over` too
const shared = text => text.slice(0, text.lastIndexOf("vec4 under("));

// Every material a rule can name: which look draws it, its colours (straight light), its settings, and the pieces lying in it.
const m = (look, tone, deep = [.02, .02, .02], k = [1, 0, 0, 0], more = {}) => ({look, tone, deep, k, ...more});
export const MATERIALS = {
  aim: m("aim", [.86, .20, .10], undefined, undefined, {self: 1}),
  fire: m("fire", [2.1, .7, .07], undefined, undefined, {self: 1, leaves: "soot"}), lava: m("lava", [2, .5, .05], undefined, undefined, {self: 1, leaves: "soot"}),
  ice: m("ice", [1, 1, 1], undefined, undefined, {bits: [["ice_block", .10, .55]], leaves: "wet"}), frost: m("ice", [1.12, 1.10, 1.06], undefined, undefined, {leaves: "rime"}), glass: m("ice", [.86, 1.06, .94], undefined, undefined, {bits: [["crystals", .10, .5]]}),
  water: m("liquid", [.075, .20, .235], [.018, .070, .105], [1, 1, .85, 0], {leaves: "wet"}), mud: m("liquid", [.115, .072, .036], [.045, .028, .015], [.25, .28, .97, .8], {leaves: "mud"}), blood: m("liquid", [.26, .010, .012], [.085, .003, .006], [.4, .75, .98, .3], {leaves: "blood"}), wax: m("liquid", [.74, .62, .40], [.55, .42, .24], [.1, .35, 1, 0]),
  smoke: m("cloud", [.46, .45, .44], [.030, .032, .040]), fog: m("cloud", [.86, .90, .94], [.22, .26, .31], [.80, 0, 0, 0]), dust: m("cloud", [.72, .54, .30], [.14, .090, .045], [.86, 0, 0, 0]),
  poison: m("poison", [.50, .68, .12], [.006, .022, .012], undefined, {leaves: "etch"}), miasma: m("poison", [.42, .30, .50], [.022, .012, .030], undefined, {leaves: "blight"}),
  lightning: m("lightning", [.4, .6, 2], undefined, undefined, {self: 1, leaves: "soot"}), darkness: m("darkness", [.1, .05, .25], undefined, [1, 0, 1, 0], {self: 1}),
  ash: m("earth", [.34, .32, .30], [.060, .056, .054], [.95, .25, 0, .22], {leaves: "ash"}), stone: m("earth", [.36, .34, .31], [.10, .095, .088], [.85, .7, 0, 0], {bits: [["mossy_stone", .10, .55], ["stones", .10, .6]], leaves: "dust"}),
  rubble: m("earth", [.34, .30, .25], [.09, .080, .068], [.75, .5, 0, 0], {bits: [["stones", .26, .6], ["rubble", .10, .45]], leaves: "dust"}), thorns: m("earth", [.13, .15, .045], [.030, .036, .014], [.85, 0, 0, 0], {bits: [["briar", .55, .55]]}),
  vines: m("earth", [.10, .20, .045], [.020, .045, .012], [.70, 0, 0, 0], {bits: [["creeper", .50, .6], ["fern", .10, .5]]}), bamboo: m("earth", [.26, .24, .10], [.070, .068, .028], [.70, 0, 0, 0], {bits: [["bamboo_shoots", .40, .7]]}),
  sand: m("earth", [.62, .46, .25], [.30, .20, .10], [1, 0, 0, 0], {leaves: "dust"}), grave: m("earth", [.30, .29, .26], [.050, .046, .042], [.85, .4, 0, .34], {bits: [["bones", .12, .5]]}), metal: m("earth", [.34, .37, .41], [.075, .083, .096], [.55, .3, 0, 0], {bits: [["blades", .40, .5]]}),
  cracked: m("earth", [.26, .20, .14], [.080, .060, .042], [.45, 1.6, 0, 0], {leaves: "dust"}), crater: m("earth", [.18, .15, .13], [.040, .034, .030], [.85, .7, 1, 0], {bits: [["stones", .10, .5]], leaves: "dust"}),
  web: m("web", [.86, .86, .80]), wind: m("wind", [.80, .88, .92], [.20, .24, .10]),
  radiance: m("qi", [1.5, 1.05, .42], undefined, [1, .85, .10, 0], {self: 1}), glyphs: m("qi", [1.5, .98, .28], undefined, [2, 1, .42, 0], {self: 1}), spirit: m("qi", [.36, 1.15, .92], undefined, [0, .70, .24, 0], {self: 1}),
  illusion: m("qi", [.80, .42, 1.3], undefined, [5, .60, .12, 0], {self: 1}), stars: m("qi", [.60, .66, 1.6], [0, 0, 0], [3, .95, .72, 0], {self: 1}), sound: m("qi", [.62, .58, 1.1], undefined, [4, .70, .20, 0], {self: 1}), generic: m("qi", null, undefined, [0, .55, .16, 0], {self: 1}),
};

// Marks an area or a blow leaves: colour as pictures store it, cover, grain.
export const MARKS = {soot: {stain: [.075, .062, .055], cover: .74, grain: .15}, wet: {stain: [.10, .11, .11], cover: .30, grain: 0}, rime: {stain: [.80, .87, .92], cover: .50, grain: .55}, mud: {stain: [.25, .19, .13], cover: .65, grain: .1},
  blood: {stain: [.33, .035, .035], cover: .82, grain: 0}, ash: {stain: [.42, .40, .38], cover: .60, grain: .4}, dust: {stain: [.56, .50, .41], cover: .50, grain: .6}, etch: {stain: [.47, .49, .22], cover: .55, grain: .75}, blight: {stain: [.17, .13, .19], cover: .55, grain: .4}};

// Things that last a moment: one quad each, drawn above everything. uA = from, to; uB = progress, size, seed.
export const BURSTS = {hit: 0, slash: 1, heal: 2, cast: 3, beam: 4, bolt: 5, blast: 6, fall: 7, miss: 8, guard: 9};
export const BURST = `#version 300 es
precision highp float; in vec2 at; out vec4 o; uniform sampler2D uNoise; uniform vec4 uA, uB; uniform vec3 uTint; uniform int uBurst; uniform float uTime;
float n(vec2 p){ return texture(uNoise,p).r; } float hash(float x){ return fract(sin(x*127.1+uB.z*311.7)*43758.5453); }
void main(){ float t=uB.x, S=uB.y, fade=1.-t; vec2 q=at-uA.zw, dir=uA.zw-uA.xy; float L=max(length(dir),.001); dir/=L; float r=length(q), a=atan(q.y,q.x); vec3 c=vec3(0.); float al=0.; vec3 hot=uTint*1.55+vec3(.26,.22,.17);
  if(uBurst==0){ c+=hot*exp(-r*r*7./(S*S))*fade*fade*1.8; for(int i=0;i<12;i++){ float f=float(i), h=hash(f), an=f*.5236+h*.7, far=(1.-pow(fade,2.4))*S*(.45+.75*hash(f+20.)); vec2 u=vec2(cos(an),sin(an)); float x=dot(q,u), y=dot(q,vec2(-u.y,u.x)), len=.28*fade*S; c+=hot*smoothstep(.045*fade+.006,.0,abs(y))*smoothstep(far-len,far,x)*smoothstep(far+.03,far,x)*fade*1.7; } }
  else if(uBurst==1){ float base=atan(dir.y,dir.x), da=mod(a-base+3.14159,6.28318)-3.14159, sweep=mix(-1.5,1.5,smoothstep(0.,.55,t)), rr=S*.85; float band=smoothstep(.20*S,.0,abs(r-rr+.10*da*da))*smoothstep(sweep+.05,sweep-.05,da)*smoothstep(sweep-2.0,sweep-.1,da); c+=hot*band*band*fade*2.2; }
  else if(uBurst==2){ c+=uTint*exp(-pow((r-S*(.35+.5*t))*4.,2.))*fade*.7+uTint*exp(-r*r*1.6/(S*S))*fade*.45; for(int i=0;i<14;i++){ float f=float(i), h=hash(f), k=fract(t*1.1+h*.5); vec2 m=q-vec2((hash(f+7.)-.5)*S*1.5+sin(t*6.+f)*.06,(hash(f+3.)-.3)*S*.9-k*S*1.25); float g=length(m); c+=uTint*(smoothstep(.06,.0,g)*2.+.0022/(g*g+.003))*sin(3.1416*k)*fade; } }
  else if(uBurst==3){ float R=S*(1.25-.5*smoothstep(0.,1.,t)), k=sin(3.1416*t), turn=a*.15915+t*.35+uB.z; for(int i=0;i<2;i++){ float f=float(i), brush=n(vec2(turn*(2.+f),.31+f*.37)), rr=R*(1.-.24*f)+(n(vec2(turn*2.,.71+f*.2))-.5)*.34*S; c+=uTint*k*smoothstep((.05+.16*brush)*S*.55,.0,abs(r-rr))*smoothstep(.36,.62,brush)*(1.5-.6*f); } c+=uTint*k*exp(-r*r*2.6/(S*S))*.35; for(int i=0;i<12;i++){ float f=float(i), h=hash(f), z=fract(t*1.5+h), an=f*.5236+h+t*1.4; float g=length(q-vec2(cos(an),sin(an))*R*1.3*(1.-z)); c+=uTint*.004/(g*g+.004)*k*z; } }
  else if(uBurst==4||uBurst==5){ vec2 p=at-uA.xy; float x=dot(p,dir), y=dot(p,vec2(-dir.y,dir.x)); if(uBurst==4){ float w=S*(.10+.05*sin(uTime*30.))*sin(3.1416*min(t*1.15,1.)); y+=(n(vec2(x*.12-uTime*.9,uB.z))-.5)*.35; float in_=smoothstep(-.1,.2,x)*smoothstep(L+.12,L-.1,x); c+=(hot*smoothstep(w,.0,abs(y))*2.+uTint*w*w*.6/(y*y+w*w*.6))*in_*(.8+.4*n(vec2(x*.3-uTime*2.,.5)))+hot*exp(-dot(q,q)*5.)*fade*1.2; }
    else { float k=min(t/.72,1.), h=k*L; vec2 m=vec2(x-h,y); float tail=smoothstep(h-1.7*S,h,x)*step(x,h); if(t<.74) c+=hot*exp(-dot(m,m)*38./(S*S))*2.4+uTint*tail*tail*smoothstep(.16*S*tail+.01,.0,abs(y+(n(vec2(x*.4,uTime))-.5)*.10))*1.3+uTint*exp(-dot(m,m)*5.)*.5; else { float z=(t-.74)/.26; c+=hot*exp(-r*r*9.)*(1.-z)*2.+uTint*smoothstep(.10,.0,abs(r-z*S*.9))*(1.-z)*1.2; } } }
  else if(uBurst==6){ float m=n(vec2(a*.4775,uB.z+r*.10)), R=S*(1.-pow(fade,3.))*(.72+.56*m), in_=smoothstep(R,R*.25,r)*fade*fade; c+=hot*smoothstep(.22+.16*fade,.0,abs(r-R))*fade*fade*(.6+1.9*m)+uTint*in_*(.3+1.6*n(at*.45+uB.z-dir*t*.3))+hot*exp(-r*r*5./(S*S))*pow(fade,3.)*1.8; }
  else if(uBurst==7){ float R=S*(.35+.75*(1.-fade*fade)), k=n(vec2(a*.95493,r*.3-t*.2)+uB.z); al=smoothstep(.42*S,.0,abs(r-R))*smoothstep(.25,.7,k)*fade*.75; c=vec3(.42,.36,.28)*al; }
  else if(uBurst==9){ float R=S*.95, cellx=abs(fract(a/6.28318*14.+floor(r*7.)*.5)-.5); c+=uTint*(smoothstep(.07,.0,abs(r-R))*1.4+smoothstep(R,R*.6,r)*smoothstep(R*.35,R,r)*(.25+.5*smoothstep(.1,.0,cellx)))*fade; }
  else { float x=dot(q,dir), y=dot(q,vec2(-dir.y,dir.x)); y+=x*x*.25; c+=vec3(.55,.6,.65)*smoothstep(.05,.0,abs(y-.25))*smoothstep(.8,.0,abs(x-mix(-.8,1.,t)))*fade; }
  c=max(c,0.); al=max(al,1.-exp(-max(c.r,max(c.g,c.b))*1.1)); c/=1.+c*.22;   // what shines brightly also covers, so its colour holds in daylight
  float b=.35*(1.-al); o=vec4(sqrt(b*b+c)-b,al); }`;
