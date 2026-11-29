# panel_cache_check.py PF.txt HUD.txt OUT -- the input of tools/panel_cache_check.c: every 60th frame of
#   build/render_replay and build/hud_replay output (session 2), split into playfield, playfield text, panel text and
#   radar, in the device units main.c's put() passes to the kit. ROM-derived: write OUT outside the repository.
# per sampled frame: pf, field (hud y<224), text (hud, panel, x<190), radar (hud, panel, x>=190), in device units
import os,sys
def frames(path):
    d={}; cur=None
    for l in open(path):
        if l[0]=='F': cur=l.split()[1]; d[cur]=[]
        elif l[0]=='S':
            p=l.split(); d[cur].append((float(p[1]),float(p[2]),float(p[3]),float(p[4]),int(p[5])))
    return d
pf=frames(sys.argv[1]); hud=frames(sys.argv[2])
keys=[k for k in hud if k in pf][::60]
def dev(s): x0,y0,x1,y1,b=s; f=lambda x:round(x*16); return '%d %d %d %d %d'%((f(x0)-1792)*8,(2240-f(y0))*8,(f(x1)-1792)*8,(2240-f(y1))*8,b)
with open(sys.argv[3],'w') as o:
    for k in keys:
        h=hud[k]
        parts=[pf[k],[s for s in h if min(s[1],s[3])<224],[s for s in h if min(s[1],s[3])>=224 and max(s[0],s[2])<190],[s for s in h if min(s[1],s[3])>=224 and max(s[0],s[2])>=190]]
        o.write('F %s %s\n'%(k,' '.join(str(len(p)) for p in parts)))
        for p in parts:
            for s in p: o.write(dev(s)+'\n')
print(len(keys))
