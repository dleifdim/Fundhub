import os,sys,collections,datetime as dt
sys.path.insert(0,'.')
import fetch_all_funds as F
api=F.Api(os.environ["SEC_API_KEY"].strip())
for pid in sys.argv[1:]:
    m=collections.defaultdict(dict)
    for r in api.pages("/v2/fund/daily-info/nav",{"proj_id":pid,"start_nav_date":"2026-12-22","end_nav_date":"2026-12-30"}):
        m[r.get("fund_class_name")][str(r["nav_date"])[:10]]=(r.get("last_val"),r.get("net_asset"),r.get("last_upd_date"))
    print("==",pid)
    for k,v in sorted(m.items(),key=str): print("RAW",pid,k,{d:v[d] for d in sorted(v)})
