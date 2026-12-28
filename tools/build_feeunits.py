"""หาหน่วยของค่าธรรมเนียมโอนและสับเปลี่ยนออกจาก PDF factsheet ของ ก.ล.ต. -> site/feeunits.json

ข้อมูล ก.ล.ต. มีแต่ตัวเลข ไม่มีหน่วย และหมายเหตุของหลายกองไม่ได้บอก จึงต้องอ่านจาก PDF
รันเองเมื่อมีกองใหม่ที่เว็บขึ้น "ไม่ระบุหน่วย" (ต้องมี pdftotext):
    python3 tools/build_feeunits.py <โฟลเดอร์เก็บ PDF>
อ่านข้อมูลกองจากเว็บจริง ไฟล์ PDF ที่มีในโฟลเดอร์แล้วจะไม่โหลดซ้ำ

ผล: {"checked": วันที่, "units": {รหัสโครงการ: {"o" (โอน) | "s" (สับเปลี่ยนออก): [ตัวเลข, หน่วยต่อ] หรือ "r"}}}
"r" = ตามที่นายทะเบียนเรียกเก็บ  เว็บใช้ผลเฉพาะเมื่อตัวเลขตรงกับข้อมูล ก.ล.ต. (feeUnit)
รับเฉพาะเมื่อ PDF เขียนตัวเลขเดียวกันติดกับ "บาท" ในบรรทัดค่าธรรมเนียมนั้น ไม่เข้าเงื่อนไขให้ข้าม ห้ามเดา
"""
import datetime, json, os, re, subprocess, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pull_live_data import bucket, get, index

PDF = "https://secdocumentstorage.blob.core.windows.net/fundfactsheet/%s.pdf"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site", "feeunits.json")
HEAD = {"o": r"การโอนหน่วย(?:ลงทุน)?", "s": r"สับเปลี่ยนหน่วยลงทุนออก"}


def text(pdf):
    t = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True).stdout.decode("utf-8", "ignore")
    t = re.sub(r"\s+", " ", t.replace("\u0e4d\u0e32", "\u0e33"))
    return t.replace("กำร", "การ").replace("บำท", "บาท").replace("รำยกำร", "รายการ").replace("รำยการ", "รายการ")


def unit(t, kind, val):
    v = r"(?<![\d.,])%s(?:\.0+)?" % re.escape(f"{val:,g}")
    if val != int(val):
        v = r"(?<![\d.,])%s0*" % re.escape(f"{val:,g}")
    for m in re.finditer(HEAD[kind], t):
        seg = re.split(r"หมายเหตุ|การโอนหน่วย" if kind == "s" else r"หมายเหตุ", t[m.end():m.end() + 130])[0]
        if re.match(r" ?\(บาท ?/ ?รายการ\) %s(?![\d,.])" % v, seg) or re.search(r"รายการละ %s ?บาท" % v, seg):
            return [val, "รายการ"]
        if re.search(v + r" ?บาท", seg):
            u = re.search(r"(?:/|ต่อ) ?(?:1 )?(รายการ|[\d,]+ หน่วย)", seg)
            if u:
                return [val, u.group(1)]
        if kind == "o" and len(re.findall(r"ตามที่นายทะเบียน(?:เรียกเก็บ|กำหนด)", seg)) >= 2:
            return "r"
    return None


def main(folder):
    os.makedirs(folder, exist_ok=True)
    _, d = index()
    c = {k: i for i, k in enumerate(d["meta"]["cols"])}
    files = sorted({bucket(r[c["proj_id"]], d["meta"]["buckets"]) for r in d["rows"]})
    need, small = {}, set()
    with ThreadPoolExecutor(6) as ex:
        for b in ex.map(lambda f: get(f"detail/{f}.js"), files):
            if not b:
                continue
            s = b.decode("utf-8")
            for rec in json.loads(s[s.index("{", s.index("FUND_DETAIL(")):s.rindex("}") + 1]).values():
                for r in rec.get("fees") or []:
                    n = str(r.get("fee_type_desc") or "")
                    kind = "o" if "การโอน" in n else "s" if "สับเปลี่ยน" in n and "OUT" in n.upper() else None
                    vals = [x for x in (r.get("rate") or 0, r.get("actual_value") or 0) if 0 < x < 999999]
                    note = " ".join(str(x) for x in rec.get("fee_notes") or [])
                    if kind and vals and max(vals) >= (5 if kind == "o" else 10):
                        need.setdefault((rec["p"], kind), set()).update(vals)
                    elif kind == "o" and vals and not re.search(r"โอน[^/]{0,60}?บาท|ตามที่นายทะเบียน", note):
                        small.add(rec["p"])   # เช่น 1 ที่ PDF เขียนว่า 10 บาท: ใช้ตัวเลขจาก PDF

    def load(p):
        f = os.path.join(folder, p + ".pdf")
        if not os.path.exists(f):
            try:
                with urllib.request.urlopen(PDF % p, timeout=60) as r:
                    b = r.read()
                open(f, "wb").write(b)
            except Exception as e:
                print("โหลดไม่ได้", p, e)
                return p, ""
        return p, text(f)

    with ThreadPoolExecutor(4) as ex:
        texts = dict(ex.map(load, sorted({p for p, _ in need} | small)))
    units, miss = {}, []
    for (p, kind), vals in sorted(need.items()):
        got = next((u for u in (unit(texts[p], kind, v) for v in sorted(vals, reverse=True)) if u), None)
        if got:
            units.setdefault(p, {})[kind] = got
        else:
            miss.append((p, kind, sorted(vals)))
    for p in sorted(small):
        m = re.search(HEAD["o"] + r" ?([\d,.]+) ?บาท", texts[p])
        got = m and unit(texts[p], "o", float(m.group(1).replace(",", "")))
        if got and got != "r":
            units.setdefault(p, {})["o"] = got
        else:
            miss.append((p, "o", "ต่ำ"))
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"checked": datetime.date.today().isoformat(), "units": units}, f, ensure_ascii=False, separators=(",", ":"))
    print(len(need), "รายการ ยืนยันได้", sum(map(len, units.values())), "ยืนยันไม่ได้", miss)


if __name__ == "__main__":
    main(sys.argv[1])
