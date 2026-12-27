"""วันหยุดซื้อขายรายกอง (กองที่ลงทุนต่างประเทศ) จากประกาศของแต่ละ บลจ. -> site/holidays/holidays.json

รูปแบบผลลัพธ์
  {"generated": ISO, "sources": {AMC: {"url":..., "note":..., "n": จำนวนโครงการ}},
   "failed": {AMC: เหตุผลที่รอบนี้อ่านไม่ได้},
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


_DEADLINE = [0.0]
_MISS = set()        # โครงการที่รอบนี้อ่านไม่สำเร็จ ("*" = ไม่รู้ว่ากองไหน) main จะคงวันหยุดเดิมไว้ให้


def over():
    """หมดเวลาที่ให้ บลจ. นี้แล้ว (กันงานค้างนานเมื่อเว็บใดช้า)"""
    if _DEADLINE[0] and time.time() > _DEADLINE[0]:
        _MISS.add("*")
        return True
    return False


def miss(projs, e):
    """จดว่าอ่านกองเหล่านี้ไม่สำเร็จ (404 = เว็บไม่มีไฟล์ของกองนั้น ไม่นับ)"""
    if getattr(e, "code", 0) != 404:
        _MISS.update(projs)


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
            if getattr(e, "code", 0) in (401, 403, 404):   # เว็บปฏิเสธหรือไม่มีหน้า: ลองซ้ำก็ได้คำตอบเดิม
                break
            if i < tries - 1:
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
        if not out:   # ชนิดหน่วยที่ต่อท้ายรหัสโดยไม่มีขีด เช่น AFMOAT-H -> AFMOAT-HA, AFMOAT-HSSF
            for r in self.rows:
                c = r["code"].upper()
                if c.startswith(b) and c[len(b):] in ("A", "D", "P", "R", "I", "X", "E", "N", "SSF", "SSFX"):
                    if not amc or r["amc"] == amc:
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


# ------------------------------------------------------------------ SCBAM (ไทยพาณิชย์): ไฟล์วันหยุดรายกองที่หน้ากองบนเว็บ บลจ. ใช้
SCBAM_HOL = "https://www.scbam.com/funddata/holiday/holiday_{}.json"
SCBAM_PAGE = "https://www.scbam.com/fund?code={}"
TH_CTRY_SKIP = {"ไม่ระบุ"}


def _ms_date(s):
    m = re.search(r"Date\((-?\d+)", s or "")
    if not m:
        return None
    return (datetime.fromtimestamp(int(m.group(1)) / 1000, timezone.utc) + timedelta(hours=7)).date().isoformat()


def scbam(funds, keep):
    import time
    rows = [r for r in funds.rows if "SCB" in (r["amc"] or "").upper()]
    res, n_ok, n_row = {}, 0, 0
    seen = set()
    for r in rows:
        if over():
            log("    หมดเวลา หยุดที่รายการนี้")
            break
        if r["proj"] in seen:
            continue
        try:
            data = json.loads(get(SCBAM_HOL.format(urllib.parse.quote(r["code"])), tries=1, timeout=30).decode("utf-8-sig"))
        except Exception as e:
            miss([r["proj"]], e)
            continue
        time.sleep(0.15)
        if not data:
            continue
        seen.add(r["proj"])
        n_ok += 1
        day = {}
        for h in data:
            iso = _ms_date(h.get("HolidayDate"))
            if not iso or not keep(iso):
                continue
            c = (h.get("Country") or "").strip()
            nm = (h.get("HolidayDetail") or "").strip().lstrip("?").strip() or "วันหยุดทำการ"
            if nm.lower() == "fund holiday":
                nm = "วันหยุดทำการของกองทุน"
            d = day.setdefault(iso, {"c": [], "n": nm})
            if c and c not in TH_CTRY_SKIP and c not in d["c"]:
                d["c"].append(c)
        for iso, d in day.items():
            res.setdefault(r["proj"], {})[iso] = (("วันหยุด" + " ".join(d["c"]) + ": ") if d["c"] else "") + d["n"]
            n_row += 1
    log(f"    SCBAM: กองที่มีไฟล์ {n_ok}, {n_row} แถว")
    return res, ["https://www.scbam.com/funds"]


# ------------------------------------------------------------------ KTAM (กรุงไทย): ปฏิทินวันหยุดกองทุนบนเว็บ บลจ. (รวมทุกกองในไฟล์เดียว)
KTAM_PAGE = "https://www.ktam.co.th/globalinvest/th/holidays"
KTAM_API = "https://www.ktam.co.th/globalinvest/webapi/api/Calendar/GetCalendar?lng=th&preview=Y&act=show&currentMonth=0&currentYear=0&fund=&selldate="


def ktam(funds, keep):
    data = json.loads(get(KTAM_API, timeout=120).decode("utf-8-sig"))
    res, n_row, cache = {}, 0, {}
    for h in data.get("holidays", []):
        iso = (h.get("hdate") or "")[:10]
        if not re.match(r"\d{4}-\d\d-\d\d$", iso) or not keep(iso) or h.get("show", "Y") != "Y":
            continue
        cn = (h.get("cname") or "").strip()
        nm = (h.get("name") or h.get("name_en") or "วันหยุดทำการ").strip()
        label = (f"วันหยุด{cn}: " if cn else "") + nm
        for code in h.get("hdatefunds") or []:
            if code not in cache:
                cache[code] = funds.projs_for(code)
            for p in cache[code]:
                d = res.setdefault(p, {})
                d[iso] = (d[iso] + " · " + label) if iso in d and label not in d[iso] else label
            n_row += 1
    log(f"    KTAM: {n_row} แถว, {len(res)} โครงการ")
    return res, [KTAM_PAGE]


# ------------------------------------------------------------------ Krungsri (กรุงศรี): ปฏิทิน PDF รายกอง (ตารางเดือนละช่อง จ.-ศ. มีรหัสประเทศใต้วันที่หยุด)
KS_PAGE = "https://www.krungsriasset.com/TH/Fund-Transaction/Fund-Calendar/"
KS_PDF = "https://www.krungsriasset.com/DataWeb/AYFWeb/pdf/fundcalendar/calendar_{}_TH.pdf"
KS_CODE = {"THA": "ไทย", "GBR": "อังกฤษ", "LUX": "ลักเซมเบิร์ก", "EU": "ยุโรป", "USA": "สหรัฐฯ", "US": "สหรัฐฯ", "IRL": "ไอร์แลนด์",
           "HKG": "ฮ่องกง", "CHN": "จีน", "JPN": "ญี่ปุ่น", "SGP": "สิงคโปร์", "IND": "อินเดีย", "VNM": "เวียดนาม", "KOR": "เกาหลีใต้",
           "TWN": "ไต้หวัน", "AUS": "ออสเตรเลีย", "FRA": "ฝรั่งเศส", "DEU": "เยอรมนี", "CHE": "สวิตเซอร์แลนด์", "IDN": "อินโดนีเซีย"}


def _clusters(vals, gap):
    vals = sorted(vals)
    out = [[vals[0]]] if vals else []
    for v in vals[1:]:
        if v - out[-1][-1] > gap:
            out.append([v])
        else:
            out[-1].append(v)
    return [sum(c) / len(c) for c in out]


def parse_ks_pdf(data, legend=None):
    import io
    import pdfplumber
    legend = dict(KS_CODE, **(legend or {}))
    out = {}
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for pg in pdf.pages:
            words = pg.extract_words(keep_blank_chars=False, use_text_flow=False)
            ptxt = pg.extract_text() or ""
            ym = re.findall(r"(25\d\d)", ptxt)
            if not ym:
                continue
            year = int(ym[0]) - 543
            start = 7 if ("กรกฎาคม" in ptxt or "ธันวาคม" in ptxt and "มกราคม" not in ptxt) else 1
            for m in re.finditer(r"([A-Z]{2,4})\s*=\s*วันหยุด\s*(\S+)", ptxt):
                legend.setdefault(m.group(1), m.group(2))
            nums = [w for w in words if re.fullmatch(r"\d{1,2}", w["text"]) and 1 <= int(w["text"]) <= 31]
            codes = [w for w in words if re.fullmatch(r"[A-Z]{2,4}(,[A-Z]{2,4})*,?", w["text"])]
            if len(nums) < 40:
                continue
            # แถวเดือนบน/ล่าง: แบ่งตามช่องว่างแนวตั้งที่กว้างที่สุดของตัวเลข
            ys = sorted(set(round(w["top"]) for w in nums))
            gaps = [(ys[i + 1] - ys[i], i) for i in range(len(ys) - 1)]
            g, gi = max(gaps)
            ysplit = (ys[gi] + ys[gi + 1]) / 2 if g > 40 else 1e9
            xs = _clusters([(w["x0"] + w["x1"]) / 2 for w in nums], 6)
            if len(xs) != 15:
                continue
            for half in (0, 1):
                inb = lambda w: (w["top"] < ysplit) if half == 0 else (w["top"] >= ysplit)
                bn = [w for w in nums if inb(w)]
                if not bn:
                    continue
                rows = _clusters([w["top"] for w in bn], 4)
                for mi in range(3):
                    cx = xs[mi * 5: mi * 5 + 5]
                    lo, hi = cx[0] - 25, cx[4] + 25
                    month = start + half * 3 + mi
                    cell = {}
                    for w in bn:
                        c = (w["x0"] + w["x1"]) / 2
                        if lo <= c <= hi:
                            col = min(range(5), key=lambda k: abs(cx[k] - c))
                            row = min(range(len(rows)), key=lambda k: abs(rows[k] - w["top"]))
                            cell[(row, col)] = int(w["text"])
                    for w in codes:
                        if not inb(w):
                            continue
                        c = (w["x0"] + w["x1"]) / 2
                        if not (lo <= c <= hi):
                            continue
                        col = min(range(5), key=lambda k: abs(cx[k] - c))
                        above = [k for k in range(len(rows)) if rows[k] < w["top"] - 2]
                        if not above:
                            continue
                        row = max(above, key=lambda k: rows[k])
                        day = cell.get((row, col))
                        if not day:
                            continue
                        try:
                            dt = date(year, month, day)
                        except ValueError:
                            continue
                        if dt.weekday() != col:      # ตรวจว่าวันในสัปดาห์ตรงช่อง จ.-ศ.
                            continue
                        for cc in w["text"].strip(",").split(","):
                            out.setdefault(dt.isoformat(), [])
                            if cc not in out[dt.isoformat()]:
                                out[dt.isoformat()].append(cc)
    lab = {}
    for iso, cc in out.items():
        names = [legend.get(c, "กองทุนหลักไม่เปิดซื้อขาย" if c == "NDL" else c) for c in cc]
        lab[iso] = "วันหยุด: " + ", ".join(names)
    return lab


def krungsri(funds, keep):
    import time
    rows = [r for r in funds.rows if "KRUNGSRI" in (r["amc"] or "").upper() or r["code"].upper().startswith("KF")]
    codes = []
    try:
        html = get(KS_PAGE, tries=1).decode("utf-8", "ignore")
        codes = sorted(set(re.findall(r"calendar_([^/\"']+?)_TH\.pdf", html)))
    except Exception as e:
        log("    Krungsri: เปิดหน้ารวมไม่ได้", e)
    if not codes:
        codes = sorted(set(r["code"] for r in rows))
    res, n_ok, n_row = {}, 0, 0
    for c in codes:
        if over():
            log("    หมดเวลา หยุดที่รายการนี้")
            break
        try:
            data = get(KS_PDF.format(urllib.parse.quote(c)), tries=1, timeout=40)
        except Exception as e:
            miss(funds.projs_for(c), e)
            continue
        time.sleep(0.2)
        if data[:4] != b"%PDF":
            continue
        try:
            lab = parse_ks_pdf(data)
        except Exception as e:
            log("    Krungsri อ่าน", c, "ไม่ได้", e)
            continue
        projs = funds.projs_for(c)
        if not lab or not projs:
            continue
        n_ok += 1
        if n_ok == 1:
            log("    ตัวอย่าง", c, sorted(lab.items())[:8])
        for iso, l in lab.items():
            if keep(iso):
                for p in projs:
                    res.setdefault(p, {})[iso] = l
                n_row += 1
    log(f"    Krungsri: อ่าน PDF ได้ {n_ok} กอง, {n_row} แถว, {len(res)} โครงการ")
    return res, [KS_PAGE]


# ------------------------------------------------------------------ UOBAM (ยูโอบี): ปฏิทินซื้อขายกองทุน FIF บนเว็บ บลจ. (ขอทีละกอง)
UOB_PAGE = "https://www.uobam.co.th/th/service/fif-calendar"
UOB_API = "https://www.uobam.co.th/th/fif_calendar_cmd/get_calendar?fundId={}"
UOB_TYPE = {"DT": "หยุดรับคำสั่งซื้อ ขายคืน และสับเปลี่ยน", "BT": "หยุดรับคำสั่งซื้อ", "ST": "หยุดรับคำสั่งขายคืน",
            "SB": "หยุดรับคำสั่งซื้อ", "SR": "หยุดรับคำสั่งขายคืน"}


def uobam(funds, keep):
    import time
    html = get(UOB_PAGE).decode("utf-8", "ignore")
    lst = re.findall(r'data-value=["\'](\d+)["\']\s+data-fund-code=["\']([^"\']+)', html)
    if not lst:
        log("    UOBAM: หน้าไม่มีรายชื่อกอง", len(html), re.sub(r"\s+", " ", html[:300]))
    res, n_row = {}, 0
    for fid, code in lst:
        if over():
            log("    หมดเวลา หยุดที่รายการนี้")
            break

        projs = funds.projs_for(code)
        if not projs:
            continue
        try:
            data = json.loads(get(UOB_API.format(fid), tries=2, timeout=40).decode("utf-8-sig"))
        except Exception as e:
            miss(projs, e)
            continue
        time.sleep(0.2)
        for h in data:
            iso = _ms_date(h.get("HolidayDate"))
            if not iso:
                try:
                    iso = date(int(h["Year"]), int(h["Month"]), int(h["Day"])).isoformat()
                except Exception:
                    continue
            if not keep(iso):
                continue
            lab = UOB_TYPE.get((h.get("TradeType") or "").upper(), "วันหยุดทำการ")
            for p in projs:
                res.setdefault(p, {})[iso] = lab
            n_row += 1
    log(f"    UOBAM: {len(lst)} กองในหน้า, {n_row} แถว, {len(res)} โครงการ")
    return res, [UOB_PAGE]


# ------------------------------------------------------------------ Eastspring (อีสท์สปริง): ปฏิทินกองทุนบนเว็บ บลจ. (ระบุกองด้วยชื่อไทยของชนิดหน่วย)
ES_PAGE = "https://www.eastspring.co.th/funds/fund-calendar"


def _nm(s):
    s = re.sub(r"\s+", "", (s or "").lower())
    return s.replace("กองทุนเปิด", "").replace("กองทุนรวม", "")


def eastspring(funds, keep):
    import http.cookiejar
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    hdr = {"User-Agent": UA}
    html = op.open(urllib.request.Request(ES_PAGE, headers=hdr), timeout=60).read().decode("utf-8", "ignore")
    tok = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', html)
    body = urllib.parse.urlencode({"__RequestVerificationToken": tok.group(1) if tok else "", "ActivityType": "5",
                                   "Year": "", "Month": ""}).encode()
    req = urllib.request.Request(ES_PAGE + "/GetAllData", data=body, headers=dict(hdr, **{"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                                 "X-Requested-With": "XMLHttpRequest", "Referer": ES_PAGE}))
    raw = op.open(req, timeout=90).read().decode("utf-8-sig")
    try:
        data = json.loads(raw)
    except Exception:
        log("    Eastspring: ไม่ได้ JSON", len(html), bool(tok), re.sub(r"\s+", " ", raw[:300]))
        data = []
    rows = [r for r in funds.rows if "EASTSPRING" in (r["amc"] or "").upper() or "อีสท์สปริง" in r["name"] or "ttb" in r["name"].lower()]
    by_name = {}
    for r in rows:
        by_name.setdefault(_nm(r["name"]), set()).add(r["proj"])
    base = {}
    for k, v in by_name.items():
        base.setdefault(re.sub(r"\(.*?\)", "", k), set()).update(v)
    res, n_row, miss = {}, 0, set()
    for h in data:
        if h.get("Activity_Type") != "วันหยุดกองทุนต่างประเทศ":
            continue
        iso = _ms_date("Date(" + str(h.get("calendarDate") or "") + ")")
        if not iso or not keep(iso):
            continue
        lab = (h.get("Description") or h.get("Title") or "วันหยุดทำการ").strip()
        for f in (h.get("Related_Funds") or "").split(","):
            nm = re.sub(r"~\d+\s*$", "", f.split("#")[0].strip()).strip()
            if not nm:
                continue
            k = _nm(nm)
            projs = by_name.get(k) or base.get(re.sub(r"\(.*?\)", "", k)) or by_name.get(k.replace("rmf", "เพื่อการเลี้ยงชีพ")) or set()
            if not projs:   # ชื่อย่อในประกาศสั้นกว่าชื่อเต็ม: หาชื่อที่ขึ้นต้นเหมือนกัน
                cand = [v for kk, v in by_name.items() if kk.startswith(k) or k.startswith(kk)]
                projs = cand[0] if len(cand) == 1 else set()
            if not projs:
                miss.add(nm)
                continue
            for p in projs:
                d = res.setdefault(p, {})
                d[iso] = lab if iso not in d or lab in d[iso] else d[iso] + " · " + lab
            n_row += 1
    log(f"    Eastspring: {len(data)} รายการ, {n_row} แถว, {len(res)} โครงการ, จับคู่ชื่อไม่ได้ {len(miss)}: {sorted(miss)[:8]}")
    return res, [ES_PAGE]


# ------------------------------------------------------------------ LH Fund (แลนด์ แอนด์ เฮ้าส์): ปฏิทินวันหยุดกองทุนบนเว็บ บลจ. (ขอทีละกองทีละเดือน)
LH_PAGE = "https://www.lhfund.co.th/th/fund-calendar"
LH_API = "https://www.lhfund.co.th/api/funds/holidays?fund={}&month={}&year={}"


def lhfund(funds, keep):
    import time
    codes = []
    try:
        html = get(LH_PAGE).decode("utf-8", "ignore")
        codes = list(dict.fromkeys(re.findall(r'value\\?"\s*:?\s*\\?"?(LH[A-Z0-9][A-Z0-9\-\.&]*)', html)))
    except Exception as e:
        log("    LH: เปิดหน้าไม่ได้", e)
    if len(codes) < 20:
        codes = [r["code"] for r in funds.rows if r["code"].upper().startswith("LH")]
    today = date.today()
    months = [((today.month - 1 + i) % 12 + 1, today.year + (today.month - 1 + i) // 12) for i in range(13)]
    res, n_row, seen = {}, 0, set()
    for c in codes:
        if over():
            log("    หมดเวลา หยุดที่รายการนี้")
            break
        projs = funds.projs_for(c)
        if not projs or (frozenset(projs) in seen):
            continue
        seen.add(frozenset(projs))
        empty = 0
        for mo, yr in months:
            try:
                d = json.loads(get(LH_API.format(urllib.parse.quote(c), mo, yr), tries=2, timeout=30).decode("utf-8-sig"))
            except Exception as e:
                miss(projs, e)
                break
            time.sleep(0.08)
            hs = d.get("holidays") or []
            empty = empty + 1 if not hs else 0
            for h in hs:
                iso = (h.get("holidayDate") or "")[:10]
                if not keep(iso):
                    continue
                for p in projs:
                    res.setdefault(p, {})[iso] = (h.get("title") or "วันหยุดทำการ").strip()
                n_row += 1
            if empty >= 4 and mo != today.month:   # ปีถัดไปยังไม่ประกาศ
                break
    log(f"    LH: {len(codes)} รหัส, {n_row} แถว, {len(res)} โครงการ")
    return res, [LH_PAGE]


# ------------------------------------------------------------------ MFC: ปฏิทินกองทุนบนเว็บ บลจ. (รายเดือน รวมทุกกอง)
MFC_PAGE = "https://mfcfund.com/fund-schedule/fund-calendar"
MFC_API = "https://mfcfund.com/api/v1/calendar?month={}-{:02d}"


def mfc(funds, keep):
    import time
    today = date.today()
    months = [(today.year + (today.month - 1 + i) // 12, (today.month - 1 + i) % 12 + 1) for i in range(13)]
    fif, allf, err = {}, {}, []
    for yr, mo in months:
        try:
            data = json.loads(get(MFC_API.format(yr, mo), tries=2).decode("utf-8-sig"))
        except Exception as e:
            err.append(e)
            _MISS.add("*")
            continue
        time.sleep(0.2)
        for h in data:
            iso = (h.get("date") or "")[:10]
            if not keep(iso):
                continue
            k = h.get("kind")
            if k == "fif-holiday":
                for c in h.get("funds") or []:
                    fif.setdefault(c, {})[iso] = (h.get("detail") or "วันหยุดกองทุนต่างประเทศ").strip()
            elif k == "holiday" and h.get("allFunds"):
                allf[iso] = (h.get("detail") or "วันหยุดทำการ").strip()
    res = {}
    for c, days in fif.items():
        for p in funds.projs_for(c):
            d = res.setdefault(p, {})
            d.update({iso: "วันหยุดไทย: " + n for iso, n in allf.items()})
            for iso, n in days.items():
                d[iso] = n if iso not in d else d[iso] + " · " + n
    if err:
        log(f"    MFC: อ่านไม่ได้ {len(err)} จาก {len(months)} เดือน ({err[-1]})")
        if len(err) == len(months):
            raise err[-1]
    log(f"    MFC: กองต่างประเทศ {len(fif)} รหัส, วันหยุดทุกกอง {len(allf)} วัน, {len(res)} โครงการ")
    return res, [MFC_PAGE]


# ------------------------------------------------------------------ ONEAM (วรรณ): ปฏิทินวันหยุดกองทุนบนเว็บ บลจ. (รวมทุกกองในคำขอเดียว)
ONE_PAGE = "https://www.one-asset.com/Calendar"
ONE_API = "https://api.one-asset.com/api/Fund/GetFundHoliday"


def oneam(funds, keep):
    today = date.today()
    lo = today - timedelta(days=14)
    body = json.dumps({"dateFrom": lo.strftime("%d/%m/%Y"), "dateTo": f"31/12/{today.year + 1}"}).encode()
    req = urllib.request.Request(ONE_API, data=body, headers={"User-Agent": UA, "Content-Type": "application/json",
                                                             "Origin": "https://www.one-asset.com", "Referer": ONE_PAGE})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read().decode("utf-8-sig"))
    res, cache, n_row = {}, {}, 0
    for h in data.get("Result") or []:
        iso = (h.get("HDate") or "")[:10]
        if not re.match(r"\d{4}-\d\d-\d\d$", iso) or not keep(iso) or date.fromisoformat(iso).weekday() > 4:
            continue
        c = h.get("FundCode") or ""
        if c not in cache:
            cache[c] = funds.projs_for(c)
        cn = (h.get("CountryNameTh") or "").strip()
        lab = (f"วันหยุด{cn}: " if cn else "") + (h.get("HDesc") or "วันหยุดทำการ").strip()
        for p in cache[c]:
            d = res.setdefault(p, {})
            d[iso] = lab if iso not in d or lab in d[iso] else d[iso] + " · " + lab
        n_row += 1
    log(f"    ONEAM: {n_row} แถว, {len(res)} โครงการ")
    return res, [ONE_PAGE]


# ------------------------------------------------------------------ TISCO: ปฏิทินกองทุนบนเว็บ บลจ. (ขอทีละเดือน)
TISCO_PAGE = "https://www.tiscoasset.com/calendar/"
TISCO_API = "https://fund.tiscoasset.com/api/inquiry-fund-calendar-cms?page_start=1&page_limit=2000"


def tisco(funds, keep):
    import time
    today = date.today()
    res, n_row, cache = {}, 0, {}
    for i in range(13):
        y, m = today.year + (today.month - 1 + i) // 12, (today.month - 1 + i) % 12 + 1
        y2, m2 = (y + 1, 1) if m == 12 else (y, m + 1)
        a = int((datetime(y, m, 1, tzinfo=timezone.utc) - timedelta(hours=7)).timestamp() * 1000)
        b = int((datetime(y2, m2, 1, tzinfo=timezone.utc) - timedelta(hours=7)).timestamp() * 1000) - 1
        req = urllib.request.Request(TISCO_API, data=json.dumps({"action_date_from": a, "action_date_to": b}).encode(),
                                     headers={"User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json, text/plain, */*",
                                              "Origin": "https://fund.tiscoasset.com", "Referer": "https://fund.tiscoasset.com/fund-calendar"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read().decode("utf-8-sig")).get("data") or []
        except Exception as e:
            log("    TISCO", y, m, e)
            _MISS.add("*")
            continue
        time.sleep(0.3)
        for h in data:
            if h.get("action_type") != 1 and "วันหยุด" not in (h.get("action_desc") or ""):
                continue
            iso = _ms_date("Date(" + str(h.get("action_date")) + ")")
            if not iso or not keep(iso):
                continue
            c = h.get("fund_short_name") or ""
            if c not in cache:
                cache[c] = funds.projs_for(c)
            for p in cache[c]:
                res.setdefault(p, {})[iso] = h.get("action_type_desc_th") or "วันหยุดรับคำสั่งซื้อ/ขายคืน/สับเปลี่ยน"
            n_row += 1
    log(f"    TISCO: {n_row} แถว, {len(res)} โครงการ")
    return res, [TISCO_PAGE]


# ------------------------------------------------------------------ DAOL: ปฏิทินกองทุนบนเว็บ บลจ. (ข้อมูลฝังในหน้า)
# วันหยุดทำการของผู้ประกอบธุรกิจหลักทรัพย์ตามประกาศ ก.ล.ต. (เพิ่มปีใหม่เมื่อประกาศ) ที่มา: https://www.thaipr.net/finance/3757818
TH_SEC = {"2027": {
    "2027-01-01": "วันขึ้นปีใหม่", "2027-02-22": "ชดเชยวันมาฆบูชา", "2027-04-06": "วันจักรี", "2027-04-13": "วันสงกรานต์",
    "2027-04-14": "วันสงกรานต์", "2027-04-15": "วันสงกรานต์", "2027-05-03": "ชดเชยวันแรงงานแห่งชาติ", "2027-05-04": "วันฉัตรมงคล",
    "2027-05-20": "วันวิสาขบูชา", "2027-06-03": "วันเฉลิมพระชนมพรรษาสมเด็จพระราชินี", "2027-07-19": "ชดเชยวันอาสาฬหบูชา",
    "2027-07-28": "วันเฉลิมพระชนมพรรษาพระบาทสมเด็จพระเจ้าอยู่หัว", "2027-08-12": "วันแม่แห่งชาติ", "2027-10-13": "วันนวมินทรมหาราช",
    "2027-10-25": "ชดเชยวันปิยมหาราช", "2027-12-06": "ชดเชยวันพ่อแห่งชาติ", "2027-12-10": "วันรัฐธรรมนูญ", "2027-12-31": "วันสิ้นปี"}}
DAOL_PAGE = "https://www.daolinvestment.co.th/mutual-fund/info/calendar"


def parse_daol(html):
    """หน้าปฏิทิน DAOL -> {รหัสกอง: {วัน: ชื่อวันหยุด}} (None = ไม่พบข้อมูลในหน้า)"""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None
    out, foreign = {}, {}
    for e in json.loads(m.group(1)).get("props", {}).get("pageProps", {}).get("initialEvents") or []:
        try:
            d = json.loads(e.get("id") or "{}")
        except Exception:
            continue
        iso, c = d.get("date"), d.get("fundCode") or e.get("fundCode")
        nm = (d.get("holidayTh") or d.get("holidayEn") or "").strip()
        if not iso or not c or not nm:
            continue
        cn = re.sub(r"\s*\(.*?\)", "", d.get("country") or "").strip().replace("ลัมเซมเบิร์ก", "ลักเซมเบิร์ก")
        lab = (f"วันหยุด{cn}: " if cn else "") + nm
        x = out.setdefault(c, {})
        x[iso] = lab if iso not in x or x[iso] in lab else x[iso] if lab in x[iso] else x[iso] + " · " + lab
        if cn != "ไทย":
            foreign.setdefault(c, set()).add(iso[:4])
    # ปีที่ประกาศวันหยุดต่างประเทศแล้วแต่ยังไม่ใส่วันหยุดไทย: เติมตามประกาศ ก.ล.ต. ไม่ให้รายการดูเหมือนครบทั้งที่ขาดสงกรานต์
    has_th = {iso for x in out.values() for iso, n in x.items() if "วันหยุดไทย" in n}
    for y, days in TH_SEC.items():
        if sum(i[:4] == y for i in has_th) >= 10:
            continue
        for c, ys in foreign.items():
            if y in ys:
                for iso, nm in days.items():
                    lab, x = f"วันหยุดไทย: {nm} (ประกาศ ก.ล.ต.)", out[c]
                    if "วันหยุดไทย" not in x.get(iso, ""):
                        x[iso] = x[iso] + " · " + lab if iso in x else lab
    return out


def by_code(data, funds, keep):
    """{รหัสกอง: {วัน: ชื่อ}} -> {โครงการ: {วัน: ชื่อ}}"""
    res = {}
    for c, days in data.items():
        for p in funds.projs_for(c):
            for iso, lab in days.items():
                if keep(iso):
                    x = res.setdefault(p, {})
                    x[iso] = lab if iso not in x or lab in x[iso] else x[iso] + " · " + lab
    return res


def daol(funds, keep):
    data = parse_daol(get(DAOL_PAGE).decode("utf-8", "ignore"))
    res = by_code(data or {}, funds, keep)
    log(f"    DAOL: {len(data or {})} รหัส, {len(res)} โครงการ")
    return res, [DAOL_PAGE]


# ------------------------------------------------------------------ BBLAM (บัวหลวง): ตารางวันหยุด PDF (แถว = กอง, คอลัมน์ = วัน, ช่องที่หยุดมีเลขวันที่)
BBL_PAGE = "https://www.bblam.co.th/investor-services/investor-resources/14424"
EN_MON = {m: i + 1 for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}


def bblam(funds, keep):
    import http.cookiejar
    import io
    import pdfplumber
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    # ผู้ใช้อนุญาตให้กด "ยอมรับคำเตือนการลงทุน" ของเว็บ บลจ. แทน (เว็บเก็บการยอมรับไว้ในคุกกี้ cookie_disclaimer=t)
    html = op.open(urllib.request.Request(BBL_PAGE, headers={"User-Agent": UA, "Cookie": "cookie_disclaimer=t"}), timeout=60).read().decode("utf-8", "ignore")
    urls = re.findall(r'(https?://[^"\'\s]+?\.pdf)', html)
    if not urls:
        log("    BBLAM: ไม่พบลิงก์ PDF ในหน้า (หน้าอาจต้องกดยอมรับคำเตือนก่อน)", len(html))
        return {}, [BBL_PAGE]
    # ปลายปีหน้าเว็บอาจมีไฟล์ทั้งปีนี้และปีหน้า: อ่านทุกไฟล์ที่เป็นตารางวันหยุด
    urls = list(dict.fromkeys(urls))
    hol = [u for u in urls if "wanhyud" in u.lower() or "วันหยุด" in urllib.parse.unquote(u)] or urls[:1]
    log(f"    BBLAM: PDF ในหน้า {len(urls)} ไฟล์ เป็นวันหยุด {len(hol)} ไฟล์")
    res, n_row, cache = {}, 0, {}
    for u in hol:
        data = get(u)
        log("    BBLAM: ไฟล์", u.rsplit("/", 1)[-1], len(data), "ไบต์")
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            year = None
            for pg in pdf.pages:
                words = pg.extract_words()
                txt = pg.extract_text() or ""
                ym = re.search(r"(25\d\d)", txt)
                if ym:
                    year = int(ym.group(1)) - 543
                mon = next((EN_MON[w["text"]] for w in words if w["text"] in EN_MON), None)
                if not (year and mon):
                    continue
                rows = {}
                for w in words:
                    rows.setdefault(round(w["top"] / 3), []).append(w)
                for ws in rows.values():
                    codes = [w["text"] for w in ws if re.match(r"^(B|BCARE|BMAPS|BGOLD|BCAP)[A-Z0-9\-&]*$", w["text"]) and len(w["text"]) > 2]
                    nums = [int(w["text"]) for w in ws if re.fullmatch(r"\d{1,2}", w["text"]) and 1 <= int(w["text"]) <= 31]
                    if not codes or not nums or len(nums) > 20:
                        continue
                    for c in codes:
                        if c not in cache:
                            cache[c] = funds.projs_for(c)
                        for d in nums:
                            try:
                                iso = date(year, mon, d).isoformat()
                            except ValueError:
                                continue
                            if not keep(iso):
                                continue
                            for p in cache[c]:
                                res.setdefault(p, {})[iso] = "วันหยุดทำการซื้อขาย (ตามตารางของ บลจ.)"
                            n_row += 1
    log(f"    BBLAM: {n_row} แถว, {len(res)} โครงการ, ตัวอย่างรหัส {sorted(cache)[:8]}")
    return res, [BBL_PAGE]


# ------------------------------------------------------------------ KKP (เกียรตินาคินภัทร): ปฏิทินซื้อขายกองทุนบนเว็บ บลจ. (ขอทีละกอง)
KKP_PAGE = "https://am.kkpfg.com/th/fund/calendar"
KKP_API = "https://am.kkpfg.com/Fund/GetFundCalendar?lang=TH&fundId={}&dateType=&month={}&year={}"


KKP_WHO = {"อเมริกัน": "สหรัฐอเมริกา", "บริติช": "อังกฤษ", "เยอรมัน": "เยอรมนี", "สวิส": "สวิตเซอร์แลนด์", "Irish": "ไอร์แลนด์",
           "USD Non-Settlement Days": "การชำระเงินดอลลาร์สหรัฐ"}


def kkp_label(remark, name):
    """'Master Fund 5, อเมริกัน' + 'Non-Dealing Days, Thanksgiving' -> 'วันหยุดกองทุนหลัก, สหรัฐอเมริกา: Thanksgiving'"""
    who = [KKP_WHO.get(w, "กองทุนหลัก" if w.startswith("Master Fund") else w) for w in re.split(r"\s*,\s*", (remark or "").strip()) if w]
    who = sorted(dict.fromkeys(who), key=lambda w: w != "ไทย")   # ไทยขึ้นก่อนเสมอ หน้าเว็บใช้คำขึ้นต้นนี้แยกวันหยุดไทย
    nm = re.sub(r"\s*\(วัน[^)]*\)", "", (name or "").strip())
    # ชื่อทางการยาวเกินช่องบนมือถือและถูกตัดกลางคำ
    nm = re.sub(r"(ชดเชย)?วันคล้ายวันพระบรมราชสมภพ.*วันพ่อแห่งชาติ", r"\1วันพ่อแห่งชาติ", nm)
    nm = re.sub(r"(ชดเชย)?วันคล้ายวันพระราชสมภพ.*วันแม่แห่งชาติ", r"\1วันแม่แห่งชาติ", nm)
    nm = re.sub(r"วันพระบาทสมเด็จพระพุทธยอดฟ้าจุฬาโลกมหาราช.*", "วันจักรี", nm)
    nm = ", ".join(x for x in re.split(r",\s+", nm) if x and not re.fullmatch(r"Non-Dealing Days?", x))
    if not who:
        return nm or "วันหยุดทำการ"
    return "วันหยุด" + ", ".join(who) + (f": {nm}" if nm else "")


def parse_kkp(raw):
    """ข้อความจาก tools/kkp_collect.js (บรรทัดละ รหัส|วัน|ชนิด|remark|dateName) -> {รหัสกอง: {วัน: ชื่อวันหยุด}} (None = ไม่ใช่ไฟล์นี้)"""
    out = {}
    for ln in raw.splitlines():
        m = re.fullmatch(r"(KKP [^|]+)\|(\d{4}-\d\d-\d\d)\|(HOLIDAY|FIFHOLIDAY)\|([^|]*)\|(.*)", ln.strip())
        if m:
            x, lab = out.setdefault(m[1], {}), kkp_label(m[4], m[5])
            x[m[2]] = x[m[2]] + " · " + lab if m[2] in x and lab not in x[m[2]] else x.get(m[2], lab)
    return out or None


def kkp(funds, keep):
    import html as _h
    import time
    raw = get(KKP_PAGE).decode("utf-8", "ignore")
    lst = dict.fromkeys(re.findall(r'\\?"fundId\\?"\s*:\s*\\?"(\d+)\\?"\s*,\s*\\?"fundCode\\?"\s*:\s*\\?"([^"\\]+)', raw))
    today = date.today()
    res, n_row = {}, 0
    for fid, code in lst:
        if over():
            log("    หมดเวลา หยุดที่รายการนี้")
            break
        code = _h.unescape(code)
        projs = funds.projs_for(code)
        if not projs:
            continue
        # เว็บนี้คืนข้อมูลของปีที่ขอลบ 2 (ขอปี Y+2 ได้ข้อมูลตั้งแต่เดือนนั้นของปี Y ถึงสิ้นปี Y+1) จึงใช้วันที่ในข้อมูลจริงเท่านั้น
        try:
            d = json.loads(get(KKP_API.format(fid, today.month, today.year + 2), tries=2, timeout=40).decode("utf-8-sig"))
        except Exception as e:
            miss(projs, e)
            continue
        time.sleep(0.15)
        for h in d.get("Data") or []:
            if h.get("dateType") not in ("HOLIDAY", "FIFHOLIDAY"):
                continue
            iso = _ms_date(h.get("atDate"))
            if not iso or not keep(iso):
                continue
            lab = kkp_label(h.get("remark"), h.get("dateName"))
            for p in projs:
                x = res.setdefault(p, {})
                x[iso] = lab if iso not in x or lab in x[iso] else x[iso] + " · " + lab
            n_row += 1
    log(f"    KKP: {len(lst)} กองในหน้า, {n_row} แถว, {len(res)} โครงการ")
    return res, [KKP_PAGE]


# ------------------------------------------------------------------ Asset Plus: ปฏิทินกองทุนบนเว็บ บลจ. (ข้อมูลฝังในหน้า)
ASP_PAGE = "https://www.assetfund.co.th/home/calendar.aspx"


def parse_assetplus(raw):
    """หน้าปฏิทิน Asset Plus -> {รหัสกอง: {วัน: ชื่อวันหยุด}} (None = ไม่พบข้อมูลในหน้า)"""
    import html as _h
    m = re.search(r"var chk_json\s*=\s*'(.*?)';", raw, re.S)
    if not m:
        return None
    out, thai = {}, set()
    for e in json.loads(m.group(1)):
        iso = (e.get("start") or "")[:10]
        if (e.get("type") or e.get("category")) == "THAI_HOLIDAY":   # วันหยุดของ บลจ. (fundcode เป็น {THAI_HOLIDAY} ไม่ใช่รหัสกอง)
            thai.add(iso)
            continue
        for c in re.findall(r"\{([^}]+)\}", e.get("fundcode") or ""):
            out.setdefault(_h.unescape(c).strip(), {})[iso] = (e.get("title") or "วันหยุดกองทุนต่างประเทศ").strip()
    # วันหยุดของ บลจ. ใช้กับทุกกอง แต่ใส่เฉพาะปีที่กองนั้นประกาศวันหยุดต่างประเทศแล้ว ไม่ให้รายการดูเหมือนครบทั้งที่ยังไม่ประกาศ
    for x in out.values():
        ys = {i[:4] for i in x}
        for iso in thai:
            if iso[:4] in ys:
                x[iso] = "วันหยุดทำการของ บลจ." + (" · " + x[iso] if iso in x else "")
    return out


def assetplus(funds, keep):
    data = parse_assetplus(get(ASP_PAGE).decode("utf-8", "ignore"))
    res = by_code(data or {}, funds, keep)
    log(f"    Asset Plus: {len(data or {})} รหัส, {len(res)} โครงการ")
    return res, [ASP_PAGE]


# ------------------------------------------------------------------ Talis (ทาลิส): ตารางวันหยุดบนเว็บ บลจ.
TALIS_PAGE = "https://www.talisam.co.th/foreign-investment-fund-holiday/"


def talis(funds, keep):
    import html as _h
    raw = get(TALIS_PAGE).decode("utf-8", "ignore")
    t = re.sub(r"<br\s*/?>", " ", raw)
    t = re.sub(r"</t[dh]>", "\t", t)
    t = re.sub(r"</(tr|p|h\d|div|li)>", "\n", t)
    t = _h.unescape(re.sub(r"<[^>]+>", "", t))
    res, n_row = {}, 0
    blocks = re.split(r"วันหยุดทำการซื้อ\s*ขายคืน\s*สับเปลี่ยนหน่วยลงทุนของกองทุนต่างประเทศ\s*ปี", t)
    for b in blocks[1:]:
        m = re.search(r"สำหรับกองทุน\s*(.*?)\n\s*(?:Date|วันที่)", b, re.S)
        if not m:
            continue
        codes = [c.strip() for c in re.split(r"[,\s]+", m.group(1)) if re.match(r"^[A-Z][A-Z0-9\-]+$", c.strip())]
        projs = set()
        for c in codes:
            projs |= funds.projs_for(c)
        for r in re.finditer(rf"(\d{{1,2}})\s*({MONTH_RE})\s*(25\d\d)\s*\t\s*([^\t\n]+)\t\s*([^\t\n]*)", b):
            try:
                iso = date(int(r.group(3)) - 543, TH_MONTH[r.group(2)], int(r.group(1))).isoformat()
            except ValueError:
                continue
            if not keep(iso):
                continue
            cn = r.group(5).strip()
            lab = (f"วันหยุด {cn}: " if cn else "") + r.group(4).strip()
            for p in projs:
                res.setdefault(p, {})[iso] = lab
            n_row += 1
    log(f"    Talis: {len(blocks) - 1} ตาราง, {n_row} แถว, {len(res)} โครงการ")
    return res, [TALIS_PAGE]


# ------------------------------------------------------------------ abrdn (อเบอร์ดีน): ตาราง PDF ครึ่งปีต่อหน้า (2 เดือนต่อแถว อา.-ส., รหัสใต้วันที่หยุด)
ABRDN_PDF = "https://www.aberdeeninvestments.com/docs?editionid=E-001137"


def abrdn(funds, keep):
    import io
    import pdfplumber
    data = get(ABRDN_PDF)
    if data[:4] != b"%PDF":
        log("    abrdn: ไม่ใช่ไฟล์ PDF", len(data))
        return {}, [ABRDN_PDF]
    res, n_row = {}, 0
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for pg in pdf.pages:
            ptxt = pg.extract_text() or ""
            ym = re.search(r"year\s+(20\d\d)\s*\((January|July)", ptxt)
            if not ym:
                continue
            year, start = int(ym.group(1)), (1 if ym.group(2) == "January" else 7)
            allc = set(re.findall(r"\(([A-Z][A-Z0-9]+(?:-[A-Z0-9]+)*)\s*\)", re.sub(r"-\s+", "-", ptxt)))
            allp = set()
            for c in allc:
                allp |= funds.projs_for(c)
            words = pg.extract_words()
            mid = pg.width / 2
            nums = [w for w in words if re.fullmatch(r"\d{1,2}", w["text"]) and 1 <= int(w["text"]) <= 31 and w["top"] > 60]
            marks = [w for w in words if re.fullmatch(r"[A-Z][A-Z0-9\-]*(,[A-Z]+)*,?", w["text"]) and w["text"] not in ("TH", "LUX") or re.fullmatch(r"(TH|LUX)(,\s*(TH|LUX))*,?", w["text"])]
            for half in (0, 1):
                hn = [w for w in nums if ((w["x0"] + w["x1"]) / 2 < mid) == (half == 0)]
                if len(hn) < 30:
                    continue
                xs = _clusters([(w["x0"] + w["x1"]) / 2 for w in hn], 8)
                if len(xs) != 7:
                    continue
                ys = sorted(set(round(w["top"]) for w in hn))
                gaps = sorted([(ys[i + 1] - ys[i], (ys[i] + ys[i + 1]) / 2) for i in range(len(ys) - 1)], reverse=True)[:2]
                cuts = sorted(g[1] for g in gaps)
                band = lambda y: sum(y > c for c in cuts)
                for w in marks:
                    c = (w["x0"] + w["x1"]) / 2
                    if (c < mid) != (half == 0):
                        continue
                    col = min(range(7), key=lambda k: abs(xs[k] - c))
                    if abs(xs[col] - c) > 30:
                        continue
                    b = band(w["top"])
                    above = [n for n in hn if band(n["top"]) == b and abs((n["x0"] + n["x1"]) / 2 - xs[col]) < 15 and n["top"] < w["top"] + 1]
                    if not above:
                        continue
                    day = int(max(above, key=lambda n: n["top"])["text"])
                    month = start + half * 3 + b
                    try:
                        dt = date(year, month, day)
                    except ValueError:
                        continue
                    if (dt.weekday() + 1) % 7 != col or not keep(dt.isoformat()):
                        continue
                    toks = [t for t in re.split(r"[,\s]+", w["text"]) if t]
                    for t in toks:
                        if t in ("TH", "LUX"):
                            projs, lab = allp, ("วันหยุดไทย" if t == "TH" else "กองทุนหลักที่ลักเซมเบิร์กไม่เปิดซื้อขาย")
                        else:
                            projs, lab = funds.projs_for(re.sub(r"-M$", "", t)), "วันหยุดทำการของกองทุน"
                        for p in projs:
                            x = res.setdefault(p, {})
                            x[dt.isoformat()] = lab if dt.isoformat() not in x or lab in x[dt.isoformat()] else x[dt.isoformat()] + " · " + lab
                        n_row += 1
    log(f"    abrdn: {n_row} แถว, {len(res)} โครงการ")
    return res, ["https://www.aberdeeninvestments.com/th-th/investor"]


ADAPTERS = [
    ("Principal", principal),
    ("KAsset", kasset),
    ("SCBAM", scbam),
    ("KTAM", ktam),
    ("Krungsri", krungsri),
    ("UOBAM", uobam),
    ("Eastspring", eastspring),
    ("LHFund", lhfund),
    ("MFC", mfc),
    ("ONEAM", oneam),
    ("TISCO", tisco),
    ("DAOL", daol),
    ("BBLAM", bblam),
    ("KKP", kkp),
    ("AssetPlus", assetplus),
    ("Talis", talis),
    ("abrdn", abrdn),
]


# เว็บ บลจ. ที่ไม่ให้ระบบอ่าน: เจ้าของบันทึกหน้าปฏิทินจากเบราว์เซอร์ แล้วแปลงด้วย  python build_holidays.py --import ไฟล์.html
MANUAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "manual_holidays")
MANUAL_PARSERS = {"DAOL": (parse_daol, DAOL_PAGE), "AssetPlus": (parse_assetplus, ASP_PAGE),
                  "KKP": (parse_kkp, KKP_PAGE)}


def import_page(path, asof=None):
    """หน้าที่บันทึกไว้ -> manual_holidays/<AMC>.json (เก็บเฉพาะรหัสกองกับวันหยุด ไม่เก็บตัวหน้าเว็บ)"""
    with open(path, encoding="utf-8", errors="ignore") as fh:
        raw = fh.read()
    for amc, (fn, url) in MANUAL_PARSERS.items():
        data = fn(raw)
        if data:
            os.makedirs(MANUAL, exist_ok=True)
            asof = asof or (datetime.now(timezone.utc) + timedelta(hours=7)).date().isoformat()
            with open(os.path.join(MANUAL, amc + ".json"), "w", encoding="utf-8") as fh:
                # หนึ่งบรรทัดต่อกอง ตัดวันที่ผ่านไปเกินเดือนทิ้ง ให้ดูความต่างใน git ได้ง่าย
                lo = (date.fromisoformat(asof) - timedelta(days=31)).isoformat()
                dump = lambda v: json.dumps(v, ensure_ascii=False)
                rows = [f"{dump(c)}: {dump({i: n for i, n in sorted(d.items()) if i >= lo})}" for c, d in sorted(data.items())]
                fh.write(f'{{"asof": {dump(asof)}, "url": {dump(url)}, "funds": {{\n' + ",\n".join(rows) + "\n}}\n")
            log(f"{amc}: {len(data)} รหัส, วันหยุดถึง {max(i for d in data.values() for i in d)}")
            return amc
    raise SystemExit("ไม่พบข้อมูลวันหยุดในไฟล์นี้")


def load_manual(amc, funds, keep):
    try:
        with open(os.path.join(MANUAL, amc + ".json"), encoding="utf-8") as fh:
            m = json.load(fh)
    except FileNotFoundError:
        return None, None
    return by_code(m["funds"], funds, keep), {"urls": [m["url"]], "asof": m["asof"], "manual": True}


def clean_label(n):
    import html as _h
    n = _h.unescape(re.sub(r"<[^>]+>", " ", n or ""))
    n = re.sub(r"(?i)\bfund holiday\b", "วันหยุดทำการของกองทุน", n)
    n = re.sub(r"\s+", " ", n).strip(" ,·")
    return n[:160] or "วันหยุดทำการ"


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
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sources": {}, "proj": {}, "failed": {}}
    only = [x.strip() for x in os.environ.get("ONLY", "").split(",") if x.strip()]
    for amc, fn in ADAPTERS:
        if only and amc not in only:   # รันเฉพาะบาง บลจ.: เก็บข้อมูลเดิมของ บลจ. อื่นไว้
            for p, rows in old.get("proj", {}).items():
                keepr = [r for r in rows if r[2] == amc and keep(r[0])]
                if keepr:
                    out["proj"].setdefault(p, []).extend(keepr)
            if amc in old.get("sources", {}):
                out["sources"][amc] = old["sources"][amc]
            if amc in old.get("failed", {}):
                out["failed"][amc] = old["failed"][amc]
            continue
        log(f"• {amc}")
        _DEADLINE[0] = time.time() + float(os.environ.get("AMC_MIN", "14")) * 60
        why = "ไม่พบข้อมูลในหน้า"
        _MISS.clear()
        try:
            res, used = fn(funds, keep)
        except Exception as e:
            log(f"  {amc} อ่านไม่ได้ ({e}) ใช้ข้อมูลเดิม")
            res, used, why = None, None, str(e)[:120]
        if not res:   # ล้มเหลวหรือไม่ได้ข้อมูล: เก็บของเดิมของ บลจ. นี้ไว้
            out["failed"][amc] = why   # tools/health_check.py ใช้รายงาน
            print(f"::warning::วันหยุด {amc}: {why}")
            res, src = load_manual(amc, funds, keep)
            if res:
                for p, days in res.items():
                    out["proj"].setdefault(p, []).extend([[d, clean_label(n), amc] for d, n in sorted(days.items())])
                out["sources"][amc] = dict(src, n=len(res))
                log(f"  {amc}: ใช้ไฟล์ที่เจ้าของบันทึก ณ {src['asof']} {len(res)} โครงการ")
                continue
            for p, rows in old.get("proj", {}).items():
                keepr = [r for r in rows if r[2] == amc and keep(r[0])]
                if keepr:
                    out["proj"].setdefault(p, []).extend(keepr)
            if amc in old.get("sources", {}):
                out["sources"][amc] = dict(old["sources"][amc], stale=True)
            continue
        # กองที่รอบนี้อ่านไม่สำเร็จ: คงวันหยุดเดิมที่ยังไม่ผ่านไว้ ไม่ให้หายเงียบ
        nk = 0
        for p, rows in old.get("proj", {}).items():
            if "*" in _MISS or p in _MISS:
                for d, n, a in rows:
                    if a == amc and keep(d) and d not in res.get(p, {}):
                        res.setdefault(p, {})[d] = n
                        nk += 1
        if _MISS:
            log(f"    อ่านไม่สำเร็จ {'บางส่วน' if '*' in _MISS else str(len(_MISS)) + ' โครงการ'} คงวันหยุดเดิมไว้ {nk} แถว")
        for p, days in res.items():
            out["proj"].setdefault(p, []).extend([[d, clean_label(n), amc] for d, n in sorted(days.items())])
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
    if len(sys.argv) > 2 and sys.argv[1] == "--import":
        for f in sys.argv[2:]:
            import_page(f)
    else:
        main()
