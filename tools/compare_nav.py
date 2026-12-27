"""ชั่วคราว (branch tmp/nav-raw-check): พิมพ์ NAV ดิบจาก ก.ล.ต. ของกองที่ค่าผิดปกติ อ่านอย่างเดียว"""
import json, os, time, urllib.parse, urllib.request

KEY = os.environ.get("SEC_API_KEY", "").strip()
Q = [("M0239_2567", "KT-GOLDUH-USD-A", "2026-05-20", "2026-05-28"), ("M1024_2567", "KT-WQUALITY-USD-A", "2026-05-22", "2026-05-29"),
     ("M0554_2567", "SIGNATURE GINCOME-USD-R", "2026-03-24", "2026-03-30"), ("M1148_2568", "SIGNATURE GINGRO-USD-R", "2026-04-03", "2026-04-23"),
     ("M0317_2559", "KF-QUALITY-ID", "2026-11-09", "2026-11-18"), ("M0074_2558", "K-JPX-C(A)", "2025-11-17", "2025-11-21"),
     ("M0588_2560", "K-APB-C(A)", "2025-11-17", "2025-11-24"), ("M0257_2564", "K-US500X-C(A)", "2025-11-17", "2025-11-24"),
     ("M0654_2551", None, "2026-12-07", "2026-12-12")]
for pid, cls, a, b in Q:
    p = {"proj_id": pid, "start_nav_date": a, "end_nav_date": b, "page_size": 100}
    if cls:
        p["fund_class_name"] = cls
    try:
        r = urllib.request.Request("https://api.sec.or.th/v2/fund/daily-info/nav?" + urllib.parse.urlencode(p),
                                   headers={"Ocp-Apim-Subscription-Key": KEY, "Accept": "application/json"})
        d = json.loads(urllib.request.urlopen(r, timeout=60).read().decode())
        it = d.get("items") or []
        skip = {"proj_id", "unique_id", "proj_name_th", "proj_name_en", "comp_name_th", "comp_name_en"}
        keys = sorted({k for i in it for k in i} - skip)
        txt = "|".join(keys) + " ## " + " ## ".join("|".join(str(i.get(k))[:24] for k in keys) for i in sorted(it, key=lambda i: str(i.get("nav_date"))))
    except Exception as e:
        txt = f"ERR {type(e).__name__} {str(e)[:100]}"
    print(f"::notice title={cls or pid}::{txt[:3800]}")
    time.sleep(0.5)
