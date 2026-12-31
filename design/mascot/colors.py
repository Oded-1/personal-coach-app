import colorsys
src=open("sketch.py").read(); exec(src[:src.index("hx=[(")])      # the same pencil and the same 3D view
def shade(h,k):                                                  # k>0 lighter, k<0 darker
    c=[int(h[i:i+2],16)/255 for i in (1,3,5)]; c=[v+(1-v)*k if k>0 else v*(1+k) for v in c]
    return "#"+"".join(f"{round(v*255):02x}" for v in c)
def solid(x0,x1,r,k,o,s,col):
    f=[P(*q,o,s) for q in ring(x0,r,k)]; b=[P(*q,o,s) for q in ring(x1,r,k)]; h=hull([(round(x,2),round(y,2)) for x,y in f+b])
    fill(h,shade(col,-.22))
    if k=="hex":
        for i,t in ((1,.28),(0,-.16),(5,-.36)):
            j=(i+1)%6; fill([f[i],f[j],b[j],b[i]],shade(col,t)); pencil([f[i],b[i]],False)
        pencil([f[2],b[2]],False)
    pencil(h); fill(f,col); pencil(f)
def bell(o,s,head,grip,ink):
    parts=[(.76,.95,"hex",head),(.08,.4,"c",grip),(.95,.29,"c",grip),(.08,.4,"c",grip),(.76,.95,"hex",head)]
    x=sum(p[0] for p in parts)/2; seg=[]
    for w,r,k,c in parts: seg.append((x-w,x,r,k,c)); x-=w
    for q in seg: solid(*q[:4],o,s,q[4])
    fx=seg[-1][0]; ov=lambda sx,cy,cz,a,b:[P(fx,cy+b*math.sin(t/12*math.pi),sx*cz+a*math.cos(t/12*math.pi),o,s) for t in range(24)]
    for sx in (-1,1): fill(ov(sx,.12,.27,.088,.118),ink)
    n=len(out); pencil([P(fx,-.1-.13*math.sin(t/10*math.pi),-.17+.034*t,o,s) for t in range(11)],False,w=4.5)
    out[n:]=[l.replace("#2b2b30",ink) for l in out[n:]]
W=[("App blue","#2f7dff","#ffc21a","#0c1a3a","blue, yellow handle"),("Real gym","#3a3b40","#c9ccd2","#ffffff","black rubber, steel handle"),("Cherry","#f0433a","#fff0dc","#3a0b0b","red, cream handle"),
("Mint","#5fd9ae","#17614e","#0d3329","mint, dark green handle"),("Grape","#8b5cf6","#ffb08a","#1e0f45","purple, peach handle"),("Tangerine","#ff8a2b","#24408e","#3b1a02","orange, navy handle"),
("Bubblegum","#ff86b8","#e02d63","#4a0f28","pink, raspberry handle"),("Vanilla","#fbe9c8","#a9673a","#3a2413","cream, brown handle"),("Neon","#c8f135","#2d2f36","#1c2106","lime, black handle")]
for i,(n,h,g,k,u) in enumerate(W):
    cx,cy=250+i%3*500,180+i//3*500; bell((cx,cy+28),104,h,g,k)
    out.append(f'<text x="{cx}" y="{cy+232}" text-anchor="middle" font-family="-apple-system,Helvetica" font-size="30" font-weight="600" fill="#222">{i+1}. {n}</text><text x="{cx}" y="{cy+264}" text-anchor="middle" font-family="-apple-system,Helvetica" font-size="21" fill="#777">{u}</text>')
open("colors.svg","w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1500 1500" width="1500" height="1500"><rect width="1500" height="1500" fill="#f7f5f0"/>{"".join(out)}</svg>')
