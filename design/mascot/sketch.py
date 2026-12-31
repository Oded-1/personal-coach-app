import math, random
random.seed(4); Y,B=math.radians(52),math.radians(20); out=[]
def P(x,y,z,o,s):                       # simple turned-and-tilted view of a 3D point
    X=x*math.cos(Y)+z*math.sin(Y); Z=-x*math.sin(Y)+z*math.cos(Y)
    return (o[0]+s*X, o[1]-s*(y*math.cos(B)-Z*math.sin(B)))
def ring(x,r,k):
    n=6 if k=="hex" else 48
    return [(x,r*math.sin(2*math.pi*i/n),r*math.cos(2*math.pi*i/n)) for i in range(n)]
def hull(p):
    p=sorted(set(p)); c=lambda o,a,b:(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0])
    def h(q):
        r=[]
        for t in q:
            while len(r)>1 and c(r[-2],r[-1],t)<=0: r.pop()
            r.append(t)
        return r[:-1]
    return h(p)+h(p[::-1])
def pencil(p,close=True,w=2.6,op=.85,times=2):
    if close: p=p+[p[0]]
    for t in range(times):
        a,b,q1,q2=[random.uniform(-1,1) for _ in range(4)]; d=[]; L=0
        for i in range(len(p)-1):
            m=max(1,int(math.dist(p[i],p[i+1])/7))
            for j in range(m):
                u=j/m; L+=7; x=p[i][0]+(p[i+1][0]-p[i][0])*u; y=p[i][1]+(p[i+1][1]-p[i][1])*u
                d.append((x+1.5*math.sin(L/47+a*3)+q1*1.3, y+1.5*math.cos(L/53+b*3)+q2*1.3))
        d.append((p[-1][0]+q1*2,p[-1][1]+q2*2))
        out.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in d)}" fill="none" stroke="#2b2b30" stroke-width="{w*(1 if t==0 else .55)}" opacity="{op*(1 if t==0 else .6)}" stroke-linecap="round" stroke-linejoin="round"/>')
def fill(p,c): out.append(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in p)}" fill="{c}"/>')
def solid(x0,x1,r,k,o,s,tone=None):
    f=[P(*q,o,s) for q in ring(x0,r,k)]; b=[P(*q,o,s) for q in ring(x1,r,k)]; h=hull([(round(x,2),round(y,2)) for x,y in f+b])
    fill(h,tone or "#dcdad4"); 
    if k=="hex":                         # top side lighter, lower side darker
        for i,c in ((1,"#efede8"),(0,"#dcdad4"),(5,"#c6c3bc")):
            j=(i+1)%6; q=[f[i],f[j],b[j],b[i]]; fill(q,c); pencil([f[i],b[i]],False)
        pencil([f[2],b[2]],False)
    pencil(h); fill(f,"#f7f5f0"); pencil(f)
def dumb(o,s,parts,face=None,rims=()):
    x=sum(p[0] for p in parts)/2; seg=[]
    for w,r,k in parts: seg.append((x-w,x,r,k)); x-=w
    for x0,x1,r,k in seg: 
        solid(x0,x1,r,k,o,s,"#bdbab3" if r<.45 else None)
    fx=seg[-1][0] if face is None or len(face)<4 else face[3]
    for r in rims: pencil([P(*q,o,s) for q in ring(fx,r,"c")],w=1.8)
    if face:
        e,dx,dy=face[:3]
        for sx in (-1,1):
            fill([P(fx,dy+e*1.3*math.sin(t/8*math.pi),sx*dx+e*math.cos(t/8*math.pi),o,s) for t in range(16)],"#2b2b30")
        pencil([P(fx,dy-.2-.12*math.sin(t/10*math.pi),-.17+.034*t,o,s) for t in range(11)],False,w=4)
def label(x,y,t,u): out.append(f'<text x="{x}" y="{y}" text-anchor="middle" font-family="-apple-system,Helvetica" font-size="30" font-weight="600" fill="#222">{t}</text><text x="{x}" y="{y+32}" text-anchor="middle" font-family="-apple-system,Helvetica" font-size="21" fill="#777">{u}</text>')
hx=[(.75,.86,"hex"),(.1,.36,"c"),(1.25,.22,"c"),(.1,.36,"c"),(.75,.86,"hex")]
dumb((375,255),135,hx)
rd=[(.3,.13,"c"),(.16,.3,"c"),(.2,.66,"c"),(.26,.95,"c"),(.1,.32,"c"),(1.15,.2,"c"),(.1,.32,"c"),(.26,.95,"c"),(.2,.66,"c"),(.16,.3,"c"),(.3,.13,"c")]
dumb((1125,255),125,rd)
dumb((375,815),135,[(.72,.9,"c"),(.12,.4,"c"),(1.15,.22,"c"),(.12,.4,"c"),(.72,.9,"c")],(.075,.24,.1),(.74,))
dumb((1125,815),138,[(.78,1.04,"hex"),(.62,.42,"c"),(.78,1.04,"hex")],(.095,.3,.1))
label(375,500,"A. Hex","the classic gym one"); label(1125,500,"B. Plates","round plates with screw ends")
label(375,1060,"C. Round","smooth round heads, small face"); label(1125,1060,"D. Short and fat hex","like A but chubby, small face")
open("sketch.svg","w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1500 1500" width="1500" height="1500"><rect width="1500" height="1500" fill="#f7f5f0"/><g transform="translate(0,205)">{"".join(out)}</g></svg>')
