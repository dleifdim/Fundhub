"""วัดว่า NAV แต่ละวันเข้าระบบ ก.ล.ต. ช้ากี่วัน แยกตาม บลจ. (ดูจากช่อง last_upd_date ที่ ก.ล.ต. ส่งมากับ NAV)
อ่านอย่างเดียว ไม่เขียนข้อมูลขึ้นเว็บ · ใช้: SEC_API_KEY=... python3 tools/nav_lag.py [กองต่อ บลจ.]
เฝ้าว่า NAV ของวันหนึ่งเปิดให้ดึงกี่โมง: python3 tools/nav_lag.py --watch 2026-12-28 (เช็กทุก 15 นาที หยุดเมื่อเจอ)"""
import collections, datetime as dt, json, os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fetch_all_funds as F

api = F.Api(os.environ["SEC_API_KEY"].strip())
# กองในประเทศจากหลาย บลจ. ที่ปกติเข้าระบบ ก.ล.ต. ในคืนถัดจากวัน NAV
WATCH = ["M0615_2562", "M0259_2560", "M0337_2550", "M0203_2560", "M0227_2562", "M0614_2560", "M0307_2563", "M0401_2550", "M0530_2551", "M0039_2536", "M0015_2536", "M0783_2569", "M0644_2553", "M0085_2566", "M0020_2539"]
if sys.argv[1:2] == ["--watch"]:
    day, end = sys.argv[2], time.time() + 5.6 * 3600
    while True:
        hit = []
        for pid in WATCH:
            for r in api.pages("/v2/fund/daily-info/nav", {"proj_id": pid, "start_nav_date": day, "end_nav_date": day}):
                if F.num(r.get("last_val")):
                    hit.append((pid, r.get("last_upd_date")))
        now = dt.datetime.now(dt.timezone(dt.timedelta(hours=7))).strftime("%Y-%m-%d %H:%M")
        print("WATCH", day, "เวลาไทย", now, "เจอ", len({p for p, _u in hit}), "จาก", len(WATCH), hit[:2], flush=True)
        if hit or time.time() > end:
            sys.exit(0)
        time.sleep(900)

PER_AMC = int(sys.argv[1]) if len(sys.argv) > 1 else 20
bkk = dt.datetime.now(dt.timezone(dt.timedelta(hours=7)))
today = bkk.date()
since = (today - dt.timedelta(days=24)).isoformat()
print("เวลาไทยที่วัด", bkk.isoformat(timespec="minutes"))

req = urllib.request.Request("https://dleifdim.github.io/Fundhub/data/fund_index.js", headers={"User-Agent": "fundhub-lag"})
txt = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
idx = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
C = {k: i for i, k in enumerate(idx["meta"]["cols"])}
by = collections.defaultdict(dict)
for r in idx["rows"]:
    if r[C["nav"]]:
        by[r[C["amc"]]].setdefault(r[C["proj_id"]], r[C["code"]])
jobs = []
for amc, ps in by.items():
    ks = sorted(ps)
    step = max(1, len(ks) // PER_AMC)
    jobs += [(amc, p) for p in ks[::step][:PER_AMC]]
print("บลจ.", len(by), "· โครงการที่สุ่ม", len(jobs))

out, bad = [], []


def one(j):
    amc, pid = j
    try:
        for r in api.pages("/v2/fund/daily-info/nav", {"proj_id": pid, "start_nav_date": since, "end_nav_date": today.isoformat()}):
            if F.num(r.get("last_val")):
                out.append((amc, pid, str(r.get("nav_date"))[:10], str(r.get("last_upd_date"))))
    except Exception as e:
        bad.append((pid, type(e).__name__))


with ThreadPoolExecutor(8) as ex:
    list(ex.map(one, jobs))
print("แถว", len(out), "· ผิดพลาด", len(bad), bad[:3])
print("ตัวอย่างแถว", out[:3])
# หนึ่งโครงการต่อวันนับครั้งเดียว: บลจ. | วัน NAV | เวลาที่เข้าระบบ (ถึงชั่วโมง) | จำนวนโครงการ
seen = {}
for amc, pid, d, u in out:
    seen[(amc, pid, d)] = min(u, seen.get((amc, pid, d), "9"))
cnt = collections.Counter((a, d, u[:13]) for (a, p, d), u in seen.items())
for (a, d, u), n in sorted(cnt.items()):
    print(f"LAG|{a}|{d}|{u}|{n}")
last = collections.Counter()
for (a, p) in {(a, p) for a, p, _d in seen}:
    last[(a, max(d for (x, q, d) in seen if q == p))] += 1
for (a, d), n in sorted(last.items()):
    print(f"LAST|{a}|{d}|{n}")
