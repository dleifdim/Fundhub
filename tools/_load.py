import json,os,datetime as D,collections as C
B='livedata/'
def js(p):
    t=open(p,encoding='utf8').read(); return json.loads(t[t.index('{'):t.rindex('}')+1])
idx=js(B+'fund_index.js'); M=idx['meta']; cols=M['cols']; rows=[dict(zip(cols,r)) for r in idx['rows']]
H={}
import glob
for p in sorted(glob.glob(B+'history/*.js')):
    H.update(js(p))
def ser(h):
    n=h.get('n')
    if not n: return []
    d=D.date.fromisoformat(n[0]); out=[]
    for x,v in zip(n[1],n[2]):
        d+=D.timedelta(days=x); out.append((d,v))
    return out
S={k:ser(v) for k,v in H.items() if v.get("n")}
R={r['code']:r for r in rows}
DV={k:[(D.date.fromisoformat(a),b) for a,b in (v.get('dv') or [])] for k,v in H.items()}
