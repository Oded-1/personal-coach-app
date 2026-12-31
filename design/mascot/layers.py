"""Builds layers.html from final.html: the approved coach as see-through layers for the app.
Run save.py, then open  layers.html?layer=body  and  layers.html?layer=shadow  (both save a .webp here).
The face is left out: static/mascot.js draws it on top, so it can blink and change mood."""
import math, os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
s = open("final.html").read()
def r(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a); s = s.replace(a, b)
i = s.index(" if(p.x<-C-.2){vec2 m="); j = s.index(" return s;}\nconst float GY")
s = s[:i] + s[j:]                                                   # no eyes and mouth
r("i<130", "i<260"); r("if(t>mx||(p.y>1.9&&d.y>0.))break;}return -1.;", "if(t>mx||(p.y>1.9&&d.y>0.))return -1.;}return t;")   # no pinholes by the handle
r("const vec3 KEY", "float HIT;\nconst vec3 KEY")
r("vec3 T=vec3(1),C=vec3(0),bg=BG*BG;", "vec3 T=vec3(1),C=vec3(0),bg=BG*BG;HIT=1.;")
r("float t=march(o,d,12.),tf", "float t=SHADOW==1&&b==0?-1.:march(o,d,12.),tf")
r("return C+T*(b==0?bg*1.4:env(d,mir));", "if(b==0)HIT=0.;return C+T*env(d,mir);")
r("   if(b>0)return C+T*bg*.75;", "   if(b>0)return C+T*bg*.75;\n   if(SHADOW==0){HIT=0.;return C;}")
r("return C+T*bg*1.4*mix(.42*vec3(k)+.58*am,vec3(1),far);", "HIT=(1.-mix(.42*k+.58*(m>0.?.25:1.),1.,far))*.62;return vec3(0);")
r("void main(){vec3 S=vec3(0);", "void main(){vec3 S=vec3(0);float A=0.;")
r("S+=min(trace(ro,normalize(f*2.22+r*u.x+up*u.y)),vec3(6));}", "vec3 c=min(trace(ro,normalize(f*2.22+r*u.x+up*u.y)),vec3(6));S+=c*HIT;A+=HIT;}")
r(" S/=float(SPP);", " S/=max(A,.001);A/=float(SPP);")
r("O=vec4(pow(clamp(k,0.,1.),vec3(1./2.05)),1);", "O=vec4(pow(clamp(k,0.,1.),vec3(1./2.05))*A,A);")
r('"#define LOOK "+i+"', '"#define SHADOW "+(Q.get("layer")=="shadow"?1:0)+"\\n#define LOOK "+i+"')
r("for(let x=0;x<N*4;x++)im.data[(N-1-y)*N*4+x]=sum[y*N*4+x]/P;", "for(let x=0;x<N;x++){const a=(y*N+x)*4,b=((N-1-y)*N+x)*4,al=sum[a+3];for(let c=0;c<3;c++)im.data[b+c]=al?255*sum[a+c]/al:0;im.data[b+3]=al/P;}")
i = s.index("const c=document.getElementById"); j = s.index('return "ok "')
# cut to the frame mascot.js uses: 860 x 760 of a 1000 wide picture, from (50, 130)
s = s[:i] + '''const c=document.getElementById("out"),k=N/1000;c.width=860*k;c.height=760*k;const x=c.getContext("2d");if(Q.get("layer")=="shadow")x.filter="blur("+5*k+"px)";x.drawImage(pic,-50*k,-130*k);
 if(Q.get("layer")=="shadow"){x.filter="none";x.globalCompositeOperation="destination-in";          // fade out before the edge of the picture
  for(const [w,h] of [[c.width,0],[0,c.height]]){const g=x.createLinearGradient(0,0,w,h);[[0,0],[.12,1],[.8,1],[1,0]].forEach(([p,a])=>g.addColorStop(p,"rgba(0,0,0,"+a+")"));x.fillStyle=g;x.fillRect(0,0,c.width,c.height);}}
 const bl=await new Promise(r=>c.toBlob(r,"image/webp",Q.get("layer")=="shadow"?.6:.9));await fetch("/coach-"+(Q.get("layer")||"body")+".webp",{method:"POST",body:bl});''' + s[j:]
r("[.95,.965,.99]", "[.62,.65,.70]")                                  # light bouncing up from a middle grey: right on light and dark
open("layers.html", "w").write(s)

# Where the face plane lands in that picture: the matrix() for mascot.js (100 units = 1 in the 3D scene)
def project(z, y):
    PA = (.235, .33, .24, .42); C = .98 + PA[3] * (1 + PA[2]) * .12; x = -C - PA[3] * (1 + PA[2] * (1 - .1 / .72))
    c, si = math.cos(.93), math.sin(.93); w = (c * x + si * z, y, -si * x + c * z)
    ro, ta = (0, 2.9, 8.1), (0, -.05, 0); f = [b - a for a, b in zip(ro, ta)]; n = math.hypot(*f); f = [v / n for v in f]
    ri = (1, 0, 0); up = (0, -f[2], f[1]); v = [a - b for a, b in zip(w, ro)]; dot = lambda a, b: sum(p * q for p, q in zip(a, b)); d = dot(v, f)
    return 500 + 2.22 * dot(v, ri) / d * 1000, 500 - 2.22 * dot(v, up) / d * 1000
o = project(0, 0); a = project(.3, 0); a2 = project(-.3, 0); b = project(0, -.2); b2 = project(0, .2)
print("matrix(%.3f %.3f %.3f %.3f %.1f %.1f)" % ((a[0]-a2[0])/60, (a[1]-a2[1])/60, (b[0]-b2[0])/40, (b[1]-b2[1])/40, o[0]-50, o[1]-130))
print("eyes should be near (157,556) (288,595):", project(-.29, .13), project(.29, .13))
