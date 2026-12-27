"""ดึงประวัติปันผลจากเว็บ บลจ. มาเสริมข้อมูล ก.ล.ต. -> site/dividends/amc.js (ใช้ใน dividends.yml)

SCBAM: ไฟล์เดียวกับที่หน้ากองบน www.scbam.com ใช้ มีทุกครั้งตั้งแต่จัดตั้งกอง พร้อมวันปิดสมุด (วันที่ NAV ลด)
ข้อมูลมาไม่ครบหรือผิดรูป: จบด้วย error และไม่แตะไฟล์เดิม
"""
import json, os, re, sys, urllib.request
from datetime import datetime, timedelta, timezone

URL = "https://www.scbam.com/funddata/dividendsall.json"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site", "dividends", "amc.js")
HEAD = "window.FUND_DIV = "
MIN_ROWS = 800


def day(s):
    m = re.search(r"Date\((-?\d+)", s or "")
    return (datetime.fromtimestamp(int(m.group(1)) / 1000, timezone.utc) + timedelta(hours=7)).date().isoformat() if m else None


def parse(rows):
    """{รหัสกอง: [[วันจ่าย, บาทต่อหน่วย, วันปิดสมุด], ...]} ใหม่ไปเก่า"""
    out = {}
    for r in rows:
        code, pay, xd, amt = (r.get("Portfolio") or "").strip(), day(r.get("PaymentDate")), day(r.get("CloseBookDate")), r.get("DividendRate")
        if not code or not pay or not isinstance(amt, (int, float)) or amt <= 0:
            continue
        out.setdefault(code, []).append([pay, amt, xd if xd and xd <= pay else None])
    # SCBDVFUND ฯลฯ คือชื่อเดิมก่อนแยกชนิดหน่วย รายการซ้ำกับ SCBDV
    out = {c: sorted(v, key=lambda x: x[0], reverse=True) for c, v in out.items() if not (c.endswith("FUND") and c[:-4] in out)}
    return dict(sorted(out.items()))


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "fundhub-data"})
    with urllib.request.urlopen(req, timeout=60) as r:
        rows = json.loads(r.read().decode("utf-8-sig"))
    data = parse(rows)
    n, old = sum(map(len, data.values())), 0
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            old = sum(map(len, json.loads(f.read()[len(HEAD):].rstrip().rstrip(";"))["d"].values()))
    print(f"SCBAM: {len(rows)} แถว -> {len(data)} กอง {n} ครั้ง (เดิม {old})")
    if len(rows) < MIN_ROWS or n < old * 0.97:
        sys.exit("::error::ข้อมูลปันผลมาไม่ครบ ใช้ไฟล์เดิมต่อ")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(HEAD + json.dumps({"src": "SCBAM", "d": data}, ensure_ascii=False, separators=(",", ":")) + ";\n")


if __name__ == "__main__":
    main()
