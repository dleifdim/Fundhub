"""ชั่วคราว (branch tmp/nav-raw-check): พิมพ์ข้อมูลดิบปันผล/ผลตอบแทนจาก ก.ล.ต. อ่านอย่างเดียว"""
import json, os, time, urllib.parse, urllib.request
KEY = os.environ.get("SEC_API_KEY", "").strip()


def get(path, p):
    r = urllib.request.Request("https://api.sec.or.th" + path + "?" + urllib.parse.urlencode(dict(p, page_size=100)),
                               headers={"Ocp-Apim-Subscription-Key": KEY, "Accept": "application/json"})
    time.sleep(0.3)
    try:
        return json.loads(urllib.request.urlopen(r, timeout=60).read().decode() or "{}").get("items") or []
    except Exception as e:
        return [{"err": type(e).__name__ + str(e)[:60]}]


def out(t, rows):
    print(f"::notice title={t}::" + " ## ".join(rows)[:3800])


R = []
for n, p in (("BCAP", "M0034_2539"), ("SCBBANKING", "M0591_2552"), ("SCBDV", "M0452_2546"), ("SCBPMO", "M0007_2538"), ("SCBGHC", "M0449_2558"), ("KTFIXPLUS", "M0031_2543")):
    it = [i for i in get("/v2/fund/daily-info/dividend-history", {"proj_id": p}) if i.get("err") or i.get("proj_id") == p]
    it.sort(key=lambda i: str(i.get("dividend_date") or i.get("book_close_date")), reverse=True)
    if n == "BCAP" or len(R) == 1:
        R.append(str(sorted(it[0])) if it else "no rows")
    R.append(n + " n=%d " % len(it) + " / ".join("|".join(str(i.get(k)) for k in ("class_abbr_name", "book_close_date", "dividend_date", "dividend_value", "err")) for i in it[:14]))
out("dividend", R)
for n, p in (("DAOL-GTECH", "M0252_2562"), ("BCAP", "M0034_2539"), ("SW-A", "M0105_2566")):
    it = get("/v2/fund/factsheet/performance", {"proj_id": p, "latest": "true"})
    it = [i for i in it if i.get("err") or ("ผลตอบแทนกองทุนรวม" in str(i.get("performance_type_desc")))]
    out("perf " + n, [str(sorted(it[0])) if it else "none"] + ["|".join(str(i.get(k)) for k in ("fund_class_name", "reference_period", "performance_value", "start_date", "end_date", "as_of_date", "last_upd_date", "err")) for i in it[:24]])
it = get("/v2/fund/general-info/profiles", {"proj_id": "M0239_2567"})
out("profile", [json.dumps({k: v for k, v in i.items() if v not in (None, "")}, ensure_ascii=False)[:1300] for i in it if "USD" in str(i.get("fund_class_name"))][:1] + [str(sorted(it[0])) if it else ""])
