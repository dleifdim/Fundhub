"""เทียบ NAV ล่าสุดที่เครื่อง GitHub ดึงจาก ก.ล.ต. กับข้อมูลบนเว็บ (ที่ PC ในไทยดึงไว้)
ใช้ตัดสินว่าย้ายงานดึงข้อมูลไปรันบน GitHub ได้หรือไม่ · ไม่เขียนข้อมูลใดๆ กลับขึ้นเว็บ"""
import json, os, sys, urllib.request, urllib.error, datetime as dt, time

SITE = "https://dleifdim.github.io/Fundhub/data/"
KEY = os.environ.get("SEC_API_KEY", "").strip()
if not KEY:
    sys.exit("ไม่มี secret SEC_API_KEY")


def get(url, headers=None, timeout=60):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "fundhub-compare"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def js_obj(txt):
    return json.loads(txt[txt.index("{"):txt.rindex("}") + 1])


def bucket(pid, n):
    h = 0
    for ch in pid:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return "b%02d" % (h % n)


idx = js_obj(get(SITE + "fund_index.js?t=%d" % time.time()))
meta, rows = idx["meta"], idx["rows"]
C = {k: i for i, k in enumerate(meta["cols"])}
nb = meta.get("buckets", 64)
cnt = {}
for r in rows:
    cnt[r[C["proj_id"]]] = cnt.get(r[C["proj_id"]], 0) + 1
# กองที่มีชนิดหน่วยเดียวและมี NAV: ไม่ต้องเลือกชนิดหน่วย เทียบตรงๆ ได้
cand = sorted((r for r in rows if cnt[r[C["proj_id"]]] == 1 and r[C["nav"]] and not r[C["ipo"]]), key=lambda r: r[C["proj_id"]])
step = max(1, len(cand) // 40)
sample = cand[::step][:40]
print(f"ข้อมูลบนเว็บสร้างเมื่อ {meta['generated_at']} · สุ่มเทียบ {len(sample)} กอง (ชนิดหน่วยเดียว)")

hist = {}
today = dt.date.today()
since = (today - dt.timedelta(days=21)).isoformat()
same = newer = older = err = 0
lines = []
for r in sample:
    code, pid = r[C["code"]], r[C["proj_id"]]
    b = bucket(pid, nb)
    if b not in hist:
        try:
            hist[b] = js_obj(get(SITE + "history/%s.js?t=%d" % (b, time.time())))
        except Exception as e:
            hist[b] = {}
    rec = hist[b].get(code, {}).get("n")
    site_d = site_v = None
    if rec:
        o = dt.date.fromisoformat(rec[0]).toordinal() + sum(rec[1])
        site_d, site_v = dt.date.fromordinal(o).isoformat(), rec[2][-1]
    try:
        d = json.loads(get(f"https://api.sec.or.th/v2/fund/daily-info/nav?proj_id={pid}&start_nav_date={since}&end_nav_date={today}&page_size=100",
                           {"Ocp-Apim-Subscription-Key": KEY, "Accept": "application/json"}))
        pts = sorted((str(i.get("nav_date"))[:10], i.get("last_val")) for i in (d.get("items") or []) if i.get("last_val"))
        gh_d, gh_v = (pts[-1] if pts else (None, None))
    except Exception as e:
        gh_d = gh_v = None
        err += 1
        lines.append(f"  {code:<18} ผิดพลาด {type(e).__name__}")
        continue
    if gh_d and site_d:
        if gh_d == site_d:
            same += 1; tag = "ตรงกัน"
            if site_v and gh_v and abs(float(gh_v) - float(site_v)) > 0.0002 * float(site_v):
                tag = f"วันตรง แต่ค่า NAV ต่าง ({site_v} vs {gh_v})"
        elif gh_d > site_d:
            newer += 1; tag = "GitHub ใหม่กว่า"
        else:
            older += 1; tag = "GitHub เก่ากว่า ⚠"
    else:
        tag = "ไม่มีข้อมูลฝั่งใดฝั่งหนึ่ง"
    lines.append(f"  {code:<18} เว็บ {site_d}  GitHub {gh_d}  {tag}")

print("\n".join(lines))
summ = f"สรุป: ตรงกัน {same} · GitHub ใหม่กว่า {newer} · GitHub เก่ากว่า {older} · ผิดพลาด {err}"
verdict = "✅ GitHub ได้ข้อมูลไม่ช้ากว่าเครื่องในไทย" if older == 0 and err <= 2 else "⚠ GitHub ได้ข้อมูลช้ากว่าบางกอง"
print(summ); print(verdict)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
        fh.write(f"### เทียบ NAV: GitHub vs เว็บ (PC)\n\nข้อมูลบนเว็บ: {meta['generated_at']}\n\n**{summ}**\n\n{verdict}\n\n```\n" + "\n".join(lines) + "\n```\n")
