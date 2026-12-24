"""วันหยุดซื้อขายรายกอง (กองที่ลงทุนต่างประเทศ) จากประกาศของแต่ละ บลจ. -> site/holidays/holidays.json

รูปแบบผลลัพธ์
  {"generated": ISO, "sources": {AMC: {"url":..., "note":..., "n": จำนวนโครงการ}},
   "proj": {proj_id: [[YYYY-MM-DD, "ชื่อวันหยุด / ประเทศ", AMC], ...]}}
เก็บตามโครงการ (proj_id) เพราะทุกชนิดหน่วยของโครงการหยุดวันเดียวกัน
เก็บเฉพาะวันตั้งแต่ 14 วันก่อนจนถึงสิ้นปีถัดไป

ทำทีละ บลจ. (adapter) ถ้า บลจ. ไหนอ่านไม่ได้ ข้ามไปและบอกใน log ไม่ทำให้ทั้งหมดล้ม
DUMP=url1,url2 : พิมพ์ข้อความของ PDF ออกมาดูโครงสร้าง (ใช้ตอนเขียน adapter ใหม่)
"""
import io, json, os, re, sys, time, urllib.request, urllib.parse
from datetime import date, datetime, timedelta, timezone

UA = "FundHub/1.0 (Thai mutual fund info site; https://dleifdim.github.io/Fundhub/; dleifdim@users.noreply.github.com)"
INDEX_URL = "https://dleifdim.github.io/Fundhub/data/fund_index.js"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site", "holidays", "holidays.json")

TH_MONTH = {"มกราคม": 1, "กุมภาพันธ์": 2, "มีนาคม": 3, "เมษายน": 4, "พฤษภาคม": 5, "มิถุนายน": 6, "กรกฎาคม": 7,
            "สิงหาคม": 8, "กันยายน": 9, "ตุลาคม": 10, "พฤศจิกายน": 11, "ธันวาคม": 12,
            "ม.ค.": 1, "ก.พ.": 2, "มี.ค.": 3, "เม.ย.": 4, "พ.ค.": 5, "มิ.ย.": 6, "ก.ค.": 7, "ส.ค.": 8, "ก.ย.": 9, "ต.ค.": 10, "พ.ย.": 11, "ธ.ค.": 12}
MONTH_RE = "|".join(sorted((re.escape(k) for k in TH_MONTH), key=len, reverse=True))


def log(*a):
    print(*a, flush=True)


def get(url, tries=3, timeout=60):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e
            time.sleep(3 * (i + 1))
    raise last


def norm(t):
    """แก้ข้อความไทยจาก PDF: สระอำแยก ช่องว่างซ้อน"""
    t = t.replace("\u0e4d\u0e32", "\u0e33")           # นิคหิต+า -> ำ
    t = re.sub(r"\s+\u0e33", "\u0e33", t)             # "ท ำ" -> "ทำ"
    t = re.sub(r"[ \t\u00a0]+", " ", t)
    return t


def pdf_text(data, engine=None):
    """ข้อความจาก PDF · ใช้ PDFium เป็นหลัก (เรียงสระ/วรรณยุกต์ไทยถูกกว่า pdfminer)"""
    engine = engine or os.environ.get("PDF_ENGINE", "pdfium")
    out = []
    if engine == "pdfium":
        try:
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(data)
            for i in range(len(doc)):
                tp = doc[i].get_textpage()
                out.append(tp.get_text_range())
            return norm("\n".join(out).replace("\r\n", "\n").replace("\r", "\n"))
        except ImportError:
            pass
    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for p in pdf.pages:
            out.append(p.extract_text() or "")
    return norm("\n".join(out))


def load_funds():
    t = get(INDEX_URL).decode("utf-8")
    d = json.loads(t[t.index("{"):t.rindex("}") + 1])
    C = {k: i for i, k in enumerate(d["meta"]["cols"])}
    amcs = {k: v[0] for k, v in d["meta"]["amcs"].items()}
    rows = [{"code": r[C["code"]], "proj": r[C["proj_id"]], "amc": amcs.get(r[C["amc"]], r[C["amc"]]),
             "name": r[C["name_th"]] or ""} for r in d["rows"]]
    return rows


def code_key(s):
    return re.sub(r"[\s\-_]", "", (s or "").upper())


class Funds:
    def __init__(self, rows):
        self.rows = rows
        self.by_code = {code_key(r["code"]): r for r in rows}

    def projs_for(self, base, amc=None):
        """รหัสกองตามประกาศ (เช่น 'PRINCIPAL APDI') -> โครงการที่ตรง (รหัสเดียวกันหรือชนิดหน่วย BASE-xxx / BASE(xx))"""
        b = (base or "").strip().upper()
        if not b:
            return set()
        k = code_key(b)
        out = set()
        if k in self.by_code:
            out.add(self.by_code[k]["proj"])
        for r in self.rows:
            if amc and r["amc"] != amc:
                continue
            c = r["code"].upper()
            if c == b or c.startswith(b + "-") or c.startswith(b + "(") or c.startswith(b + " "):
                out.add(r["proj"])
        return out


# ------------------------------------------------------------------ Principal
PRINCIPAL_PAGE = "https://www.principal.th/th/fund-holiday-update"


def principal(funds, keep):
    html = get(PRINCIPAL_PAGE).decode("utf-8", "ignore")
    links = re.findall(r'href="([^"]+\.pdf)"', html)
    # ใช้ไฟล์ "ตารางแสดงวันหยุดทำการ..." (รวมวันหยุดกองทุน Principal ปี XXXX) เป็นข้อความเรียงทีละวัน
    want = [u for u in links if "Principal" in urllib.parse.unquote(u) and "รวมวันหยุด" in urllib.parse.unquote(u)]
    res, used = {}, []
    for u in want:
        url = urllib.parse.urljoin(PRINCIPAL_PAGE, u)
        txt = pdf_text(get(url))
        used.append(url)
        parse_principal(txt, funds, res, keep)
    return res, used


def parse_principal(txt, funds, res, keep):
    # แต่ละหัวตาราง: "...สับเปลี่ยนหน่วยลงทุนของ <ชื่อกอง (PRINCIPAL XXX)> ... (ประจำปี2570) (TH, US, ...)" ตามด้วยบรรทัด "วันที่ D เดือน ชื่อวันหยุด"
    blocks = re.split(r"ตารางแสดงวันหยุดทำการซื้อ\s*/\s*ขายคืน\s*/\s*สับเปลี่ยนหน่วยลงทุน", txt)
    nrow = 0
    for b in blocks[1:]:
        ym = re.search(r"ประจำปี\s*(25\d\d)", b)
        if not ym:
            continue
        year = int(ym.group(1)) - 543
        head = b[:ym.start()]
        codes = re.findall(r"\(\s*([A-Z][A-Za-z0-9&\-\. ]{2,40}?)\s*\)", head)   # (PRINCIPAL APDI) (SIGNATURE GINCOME)
        projs = set()
        for c in codes:
            projs |= funds.projs_for(re.sub(r"\s+", " ", c), "Principal")
        if not projs:
            continue
        for m in re.finditer(rf"วันที่\s*(\d{{1,2}})\s*({MONTH_RE})\s*(25\d\d)?\s*([^\n]*)", b):
            d, mo, y2, name = int(m.group(1)), TH_MONTH[m.group(2)], m.group(3), m.group(4).strip()
            yy = int(y2) - 543 if y2 else year
            try:
                iso = date(yy, mo, d).isoformat()
            except ValueError:
                continue
            if not keep(iso):
                continue
            name = re.sub(r"\s*-ต่อ-\s*", "", name)[:90]
            for p in projs:
                res.setdefault(p, {})[iso] = name or "วันหยุดทำการ"
            nrow += 1
    log(f"    Principal: อ่านได้ {nrow} แถว")


# ------------------------------------------------------------------ KAsset (กสิกรไทย)
KASSET_PAGE = "https://www.kasikornasset.com/th/calendar/Pages/download.aspx"
KASSET_PDF = "https://www.kasikornasset.com/th/calendar/Documents/HdayFIFt.pdf"


def kasset(funds, keep):
    txt = pdf_text(get(KASSET_PDF))
    res, nrow = {}, 0
    year, projs, cur = None, set(), None
    for line in txt.split("\n"):
        line = line.strip()
        if not line:
            continue
        ym = re.search(r"ประจำปี\s*(25\d\d)", line)
        if ym:
            year, projs, cur = int(ym.group(1)) - 543, set(), None
            continue
        if line.startswith("ข้อมูล ณ") or line.startswith("FFS"):
            cur = None
            continue
        mc = re.search(r"\(\s*(K-[A-Za-z0-9\-\(\)&\.]+?)\s*\)\s*$", line)
        if mc and not re.match(r"\d", line):
            projs, cur = funds.projs_for(mc.group(1)), None
            continue
        m = re.match(rf"(\d{{1,2}})\s+({MONTH_RE})\s*(.*)$", line)
        if m and year and projs:
            try:
                iso = date(year, TH_MONTH[m.group(2)], int(m.group(1))).isoformat()
            except ValueError:
                cur = None
                continue
            cur = iso if keep(iso) else None
            if cur:
                for p in projs:
                    res.setdefault(p, {})[cur] = "วันหยุด: " + m.group(3).strip()
                nrow += 1
            continue
        if cur and projs:   # บรรทัดต่อของรายชื่อประเทศ
            for p in projs:
                res[p][cur] = (res[p][cur] + " " + line)[:140]
    log(f"    KAsset: อ่านได้ {nrow} แถว, {len(res)} โครงการ")
    return res, [KASSET_PAGE]


ADAPTERS = [
    ("Principal", principal),
    ("KAsset", kasset),
]


def main():
    dump = [u for u in os.environ.get("DUMP", "").split(",") if u.strip()]
    if dump:
        for u in dump:
            log("=" * 30, u)
            try:
                data = get(u.strip())
                if data[:4] == b"%PDF":
                    for eng in ("pdfium", "pdfplumber"):
                        log(f"--- {eng}")
                        log(pdf_text(data, eng)[:3000])
                else:
                    log(data.decode("utf-8", "ignore")[:6000])
            except Exception as e:
                log("อ่านไม่ได้", e)
        return

    today = date.today()
    lo, hi = (today - timedelta(days=14)).isoformat(), date(today.year + 1, 12, 31).isoformat()
    keep = lambda iso: lo <= iso <= hi
    funds = Funds(load_funds())
    log(f"กองทั้งหมด {len(funds.rows):,} ชนิดหน่วย")
    try:
        with open(OUT, encoding="utf-8") as fh:
            old = json.load(fh)
    except Exception:
        old = {"proj": {}, "sources": {}}
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sources": {}, "proj": {}}
    only = [x.strip() for x in os.environ.get("ONLY", "").split(",") if x.strip()]
    for amc, fn in ADAPTERS:
        if only and amc not in only:
            continue
        log(f"• {amc}")
        try:
            res, used = fn(funds, keep)
        except Exception as e:
            log(f"  {amc} อ่านไม่ได้ ({e}) ใช้ข้อมูลเดิม")
            res, used = None, None
        if res is None:   # ล้มเหลว: เก็บของเดิมของ บลจ. นี้ไว้
            for p, rows in old.get("proj", {}).items():
                keepr = [r for r in rows if r[2] == amc and keep(r[0])]
                if keepr:
                    out["proj"].setdefault(p, []).extend(keepr)
            if amc in old.get("sources", {}):
                out["sources"][amc] = dict(old["sources"][amc], stale=True)
            continue
        for p, days in res.items():
            out["proj"].setdefault(p, []).extend([[d, n, amc] for d, n in sorted(days.items())])
        out["sources"][amc] = {"urls": used, "n": len(res), "asof": today.isoformat()}
        log(f"  {amc}: {len(res)} โครงการ")
    for p in out["proj"]:
        out["proj"][p].sort()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    log(f"บันทึก {OUT}: {len(out['proj'])} โครงการ จาก {len(out['sources'])} บลจ.")
    # ตัวอย่างให้ตรวจ
    for p in list(out["proj"])[:3]:
        cs = [r["code"] for r in funds.rows if r["proj"] == p][:3]
        log("  ตัวอย่าง", p, cs, out["proj"][p][:6])


if __name__ == "__main__":
    main()
