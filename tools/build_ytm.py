"""อ่าน Yield to Maturity (YTM) จาก PDF factsheet ของ ก.ล.ต. -> site/ytm.json

ไม่ใช้ค่า yield_to_maturity ใน API ของ ก.ล.ต. เพราะบาง บลจ. ส่งค่าผิด (KTAM ไม่ตรงกับ PDF ทั้ง 20 โครงการ,
First Plus เล็กกว่าจริง 100 เท่า, DAOL ส่ง 0) และช้ากว่า PDF ราว 1 เดือน ตรวจเมื่อ 30 ธ.ค. 2569

รัน (ต้องมี pdftotext):  python3 tools/build_ytm.py <โฟลเดอร์เก็บ PDF>
PDF ที่มีในโฟลเดอร์แล้วจะไม่โหลดซ้ำ อ่านรายชื่อกองจากเว็บจริง

ผล: {"checked": วันที่, "ytm": {รหัสโครงการ: [ค่า, วันที่ของข้อมูล]}}  YTM เป็นของทั้งพอร์ต ทุกชนิดหน่วยจึงใช้ค่าเดียวกัน
รับเฉพาะตัวเลขที่อยู่ติดคำว่า Yield to Maturity และต้องอ่านวันที่ได้ ไม่เข้าเงื่อนไขให้ข้าม ห้ามเดา
"""
import datetime, json, os, re, subprocess, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pull_live_data import bucket, get, index

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site", "ytm.json")
HOST = "https://secdocumentstorage.blob.core.windows.net/fundfactsheet/"
BOND = {"mm", "bond_th", "bond_fif"}
LOW, HIGH = 0.1, 25     # ต่ำกว่านี้คือกองที่ถือผ่านกองทุนอื่น ตัวเลขนับเฉพาะเงินฝากที่ถือเอง
KEEP_DAYS = 120         # ข้อมูลเก่ากว่านี้ไม่แสดง
MIN = 120               # อ่านได้น้อยกว่านี้แปลว่ามีอะไรพัง ไม่เขียนทับไฟล์เดิม
VAL = re.compile(r"(?:yield[ \t]*to[ \t]*maturity|YTM)[ \t]*(?:\(YTM\))?[ \t]*[:=]?[ \t]*(-?\d+(?:\.\d+)?)[ \t]*%?(?=\s|$|ต)", re.I)
DATE = re.compile(r"ณ[^\d\n]{0,3}ว[^\d\n]{0,3}น[^\d\n]{0,4}ท[^\d\n]{0,5}(\d{1,2})[ \t]+([^\d\n]{3,18}?)[ \t]+(25\d\d)")
MONTHS = ["มกราคม มค", "กุมภาพันธ์ กพ", "มีนาคม มีค", "เมษายน เมย", "พฤษภาคม พค", "มิถุนายน มิย",
          "กรกฎาคม กค", "สิงหาคม สค", "กันยายน กย", "ตุลาคม ตค", "พฤศจิกายน พย", "ธันวาคม ธค"]


def cons(s):
    return re.sub(r"[^ก-ฮ]", "", s)


MONTH = {cons(w): i for i, m in enumerate(MONTHS, 1) for w in m.split()}


def month(s):
    """เลขเดือน เทียบจากพยัญชนะ เพราะฟอนต์ใน PDF บางไฟล์ทำให้สระหรืออักษรบางตัวหาย (Principal: "พฤศ ิ ายน")"""
    k = cons(s)
    if k in MONTH:
        return MONTH[k]
    if len(k) < 4:
        return None
    hit = set()
    for w, i in MONTH.items():
        it = iter(w)
        if len(w) > 2 and w[0] == k[0] and w[-1] == k[-1] and all(c in it for c in k):
            hit.add(i)
    return hit.pop() if len(hit) == 1 else None

def parse(t):
    """(ค่า YTM, วันที่ข้อมูล) จากข้อความใน PDF หรือ None"""
    t = t.replace("\u0e4d\u0e32", "\u0e33")
    vals = {float(m[1]) for m in VAL.finditer(t)}
    vals = {v for v in vals if v}
    if len(vals) != 1:          # ไม่มีค่า หรือแต่ละหน้าไม่ตรงกัน
        return None
    for d, m, y in DATE.findall(t):
        mm = month(m)
        if mm:
            try:
                return next(iter(vals)), datetime.date(int(y) - 543, mm, int(d)).isoformat()
            except ValueError:
                pass
    return None


def fetch(pid, folder):
    """'ok' | 'missing' (404) | 'fail'"""
    p = os.path.join(folder, pid + ".pdf")
    if os.path.exists(p):
        return "ok"
    for i in range(3):
        try:
            with urllib.request.urlopen(HOST + pid + ".pdf", timeout=60) as r:
                b = r.read()
            if not b.startswith(b"%PDF"):
                return "missing"
            with open(p + ".tmp", "wb") as fh:
                fh.write(b)
            os.replace(p + ".tmp", p)
            return "ok"
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return "missing"
        except Exception:
            pass
        time.sleep(3 * (i + 1))
    return "fail"


def read(pid, folder):
    s = fetch(pid, folder)
    if s != "ok":
        return pid, s, None
    try:
        t = subprocess.run(["pdftotext", "-layout", os.path.join(folder, pid + ".pdf"), "-"], capture_output=True, timeout=60).stdout.decode("utf-8", "ignore")
    except subprocess.TimeoutExpired:
        return pid, "fail", None
    return pid, "ok", parse(t)


def projects():
    """โครงการตราสารหนี้ทั้งหมด และกองประเภทอื่นที่ ก.ล.ต. มีค่า YTM"""
    _, d = index()
    c = {k: i for i, k in enumerate(d["meta"]["cols"])}
    pid = {r[c["proj_id"]] for r in d["rows"] if r[c["type"]] in BOND}
    of = {r[c["code"]]: r[c["proj_id"]] for r in d["rows"]}
    files = sorted({bucket(p, d["meta"]["buckets"]) for p in of.values()})
    with ThreadPoolExecutor(8) as ex:
        for b in ex.map(lambda f: get(f"detail/{f}.js"), files):
            if not b:
                continue
            s = b.decode("utf-8")
            for code, rec in json.loads(s[s.index("{", s.index("FUND_DETAIL(")):s.rindex("}") + 1]).items():
                if any(float(x.get("yield_to_maturity") or 0) > 0 for x in rec.get("statistics") or []) and code in of:
                    pid.add(of[code])
    return sorted(pid)


def main(folder):
    os.makedirs(folder, exist_ok=True)
    try:
        with open(OUT, encoding="utf-8") as fh:
            old = json.load(fh)["ytm"]
    except (OSError, ValueError, KeyError):
        old = {}
    ps, out, n = projects(), {}, {"ok": 0, "missing": 0, "fail": 0}
    today = datetime.date.today()
    floor = (today - datetime.timedelta(days=KEEP_DAYS)).isoformat()
    with ThreadPoolExecutor(8) as ex:
        for pid, s, v in ex.map(lambda p: read(p, folder), ps):
            n[s] += 1
            if s == "fail" and pid in old:      # โหลดไม่ได้รอบนี้ ใช้ค่าเดิมจนกว่าจะเก่าเกิน
                v = old[pid]
            if v and LOW <= v[0] <= HIGH and floor <= v[1] <= today.isoformat():
                out[pid] = [round(v[0], 2), v[1]]
    print(f"โครงการ {len(ps)} · PDF {n} · มี YTM {len(out)} (เดิม {len(old)})")
    if len(out) < max(MIN, len(old) * 0.7):
        print("::error::อ่าน YTM ได้น้อยผิดปกติ ไม่เขียนทับไฟล์เดิม")
        sys.exit(1)
    if out == old:
        print("ไม่มีอะไรเปลี่ยน")
        return
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"checked": today.isoformat(), "ytm": dict(sorted(out.items()))}, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/ytm-pdf")
