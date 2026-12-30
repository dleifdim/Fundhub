import sys
exec(open('tools/_load.py').read())
O,OH,OR=S,H,R
def load(b):
    HH={}
    for p in glob.glob(b+'/history/*.js'): HH.update(js(p))
    return HH,{k:ser(v) for k,v in HH.items() if v.get('n')}
N,NS=load(sys.argv[1]); ni=js(sys.argv[1]+'/fund_index.js')
print('old',len(O),'new',len(NS),'lost',[k for k in O if k not in NS],'gained',[k for k in NS if k not in O],'rows',len(ni['rows']))
P=C.defaultdict(list)
for k in O: P[R[k]['proj_id']].append(k)
def mixed(SS):
    a={}
    for p,ks in P.items():
        for x in ks:
            sx=dict(SS.get(x,[])[-12:])
            for y in ks:
                if x==y: continue
                sy=dict(SS.get(y,[])[-12:]); ds=sorted(set(sx)&set(sy))
                for q,d in zip(ds,ds[1:]):
                    if sx[d]==sy[d] and abs(sx[q]/sy[q]-1)>.0005 and d>=D.date(2026,12,22): a.setdefault(x,set()).add(d)
    return a
mo,mn=mixed(O),mixed(NS); print('mixed old',len(mo),'new',len(mn),{k:[str(d) for d in v] for k,v in list(mn.items())[:20]})
rem,add,chg=C.defaultdict(list),0,C.defaultdict(list)
for k in O:
    a,b=dict(O[k]),dict(NS.get(k,[]))
    for d in a:
        if d not in b: rem[k].append(d)
        elif a[d]!=b[d]: chg[k].append((str(d),a[d],b[d]))
    add+=len(set(b)-set(a))
print('funds w/ removed',len(rem),'pts',sum(map(len,rem.values())),'added pts',add,'changed',len(chg))
odd=[k for k in rem if k not in mo]; print('removed not flagged mixed',len(odd),[(k,[str(d) for d in rem[k]][:4]) for k in odd[:40]])
print('changed not mixed',[(k,v[:3]) for k,v in chg.items() if k not in mo][:25])
print('single-class removed',[k for k in rem if len(P[R[k]['proj_id']])==1][:20])
print('removed before 22 dec',[(k,[str(x) for x in d if x<D.date(2026,12,22)][:4]) for k,d in rem.items() if min(d)<D.date(2026,12,22)][:20])
c=C.Counter(str(s[-1][0]) for s in NS.values()); print(sorted(c.items())[-9:])
for k in('SCBS&P500','SCBS&P500E','SCBS&P500-SSF','PRINCIPAL VNEQ-USD','SIGNATURE GINCOME-USD-A','KFS100-A','MBT-PVD'): print(k,[(str(d),v) for d,v in NS[k][-3:]],N[k].get('a'))
print('BIG'); 
for k,s in NS.items():
    r=R.get(k); 
    if not r: continue
    lim=.07 if r['type'][:2] in('bo','mm') else .12
    for (d0,a),(d1,b) in zip(s[-10:],s[-9:]):
        if d1>=D.date(2026,12,19) and abs(b/a-1)>lim: print(k,d0,a,d1,b)
