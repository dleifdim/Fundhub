# อ่าน "ทรัพย์สินที่ลงทุน 5 อันดับแรกของกองทุนหลัก" และ "การจัดสรรการลงทุนในต่างประเทศของกองทุนหลัก"
# จาก factsheet (PDF) ของกอง feeder ที่ ก.ล.ต. เก็บไว้ · อ่านตามตำแหน่งบนหน้า เพราะ factsheet ส่วนใหญ่วาง 2 คอลัมน์
import re
import pdfplumber

THAI_MARKS = re.compile(r"[\u0E31\u0E34-\u0E3A\u0E47-\u0E4E]")
NUM_END = re.compile(r"^(.*?)[\s:]*(-?\d{1,3}(?:,\d{3})*\.\d{1,4}|-?\d{1,3})\s*%?\s*$")
TH_MON = {"ม.ค.": 1, "มกราคม": 1, "ก.พ.": 2, "กุมภาพันธ์": 2, "มี.ค.": 3, "มีนาคม": 3, "เม.ย.": 4, "เมษายน": 4,
          "พ.ค.": 5, "พฤษภาคม": 5, "มิ.ย.": 6, "มิถุนายน": 6, "ก.ค.": 7, "กรกฎาคม": 7, "ส.ค.": 8, "สิงหาคม": 8,
          "ก.ย.": 9, "กันยายน": 9, "ต.ค.": 10, "ตุลาคม": 10, "พ.ย.": 11, "พฤศจิกายน": 11, "ธ.ค.": 12, "ธันวาคม": 12}
EN_MON = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}

# ชื่อประเทศ (ไทย/อังกฤษ) -> รหัส ISO 2 ตัว
CTRY = {
    "US": ["สหรัฐอเมริกา", "สหรัฐฯ", "สหรัฐ", "อเมริกา", "UNITED STATES", "UNITED STATES OF AMERICA", "USA", "U.S.", "US"],
    "CA": ["แคนาดา", "CANADA"], "MX": ["เม็กซิโก", "MEXICO"], "BR": ["บราซิล", "BRAZIL"], "CL": ["ชิลี", "CHILE"],
    "PE": ["เปรู", "PERU"], "CO": ["โคลอมเบีย", "COLOMBIA"], "AR": ["อาร์เจนตินา", "ARGENTINA"],
    "GB": ["สหราชอาณาจักร", "อังกฤษ", "UNITED KINGDOM", "UK", "GREAT BRITAIN", "BRITAIN"],
    "IE": ["ไอร์แลนด์", "IRELAND"], "FR": ["ฝรั่งเศส", "FRANCE"], "DE": ["เยอรมนี", "เยอรมัน", "GERMANY"],
    "NL": ["เนเธอร์แลนด์", "NETHERLANDS", "THE NETHERLANDS"], "CH": ["สวิตเซอร์แลนด์", "สวิส", "SWITZERLAND"],
    "IT": ["อิตาลี", "ITALY"], "ES": ["สเปน", "SPAIN"], "SE": ["สวีเดน", "SWEDEN"], "DK": ["เดนมาร์ก", "DENMARK"],
    "NO": ["นอร์เวย์", "NORWAY"], "FI": ["ฟินแลนด์", "FINLAND"], "BE": ["เบลเยียม", "BELGIUM"],
    "AT": ["ออสเตรีย", "AUSTRIA"], "PT": ["โปรตุเกส", "PORTUGAL"], "LU": ["ลักเซมเบิร์ก", "LUXEMBOURG"],
    "PL": ["โปแลนด์", "POLAND"], "GR": ["กรีซ", "GREECE"], "TR": ["ตุรกี", "TURKEY", "TURKIYE"], "RU": ["รัสเซีย", "RUSSIA"],
    "JP": ["ญี่ปุ่น", "JAPAN"], "CN": ["จีน", "CHINA", "CHINA (MAINLAND)", "MAINLAND CHINA"], "HK": ["ฮ่องกง", "HONG KONG"],
    "TW": ["ไต้หวัน", "TAIWAN", "TAIWAN, PROVINCE OF CHINA", "TAIWAN PROVINCE OF CHINA", "CHINESE TAIPEI"], "KR": ["เกาหลีใต้", "เกาหลี", "SOUTH KOREA", "KOREA", "KOREA (SOUTH)", "KOREA, REPUBLIC OF", "REPUBLIC OF KOREA"],
    "IN": ["อินเดีย", "INDIA"], "SG": ["สิงคโปร์", "SINGAPORE"], "MY": ["มาเลเซีย", "MALAYSIA"],
    "ID": ["อินโดนีเซีย", "INDONESIA"], "PH": ["ฟิลิปปินส์", "PHILIPPINES"], "TH": ["ไทย", "ประเทศไทย", "THAILAND"],
    "VN": ["เวียดนาม", "VIETNAM", "VIET NAM"], "IS": ["ไอซ์แลนด์", "ICELAND"], "CY": ["ไซปรัส", "CYPRUS"], "GG": ["เกิร์นซีย์", "GUERNSEY"], "VG": ["หมู่เกาะบริติชเวอร์จิน", "BRITISH VIRGIN ISLANDS", "VIRGIN ISLANDS, BRITISH"], "AU": ["ออสเตรเลีย", "AUSTRALIA"], "NZ": ["นิวซีแลนด์", "NEW ZEALAND"],
    "ZA": ["แอฟริกาใต้", "SOUTH AFRICA"], "SA": ["ซาอุดีอาระเบีย", "SAUDI ARABIA"], "AE": ["สหรัฐอาหรับเอมิเรตส์", "UNITED ARAB EMIRATES", "UAE"],
    "IL": ["อิสราเอล", "ISRAEL"], "QA": ["กาตาร์", "QATAR"], "KW": ["คูเวต", "KUWAIT"], "EG": ["อียิปต์", "EGYPT"],
    "BM": ["เบอร์มิวดา", "BERMUDA"], "KY": ["หมู่เกาะเคย์แมน", "เคย์แมน", "CAYMAN ISLANDS"], "JE": ["เจอร์ซีย์", "JERSEY"],
    "UY": ["อุรุกวัย", "URUGUAY"], "HU": ["ฮังการี", "HUNGARY"], "CZ": ["เช็ก", "สาธารณรัฐเช็ก", "CZECH REPUBLIC", "CZECHIA"],
    "RO": ["โรมาเนีย", "ROMANIA"], "NG": ["ไนจีเรีย", "NIGERIA"], "KZ": ["คาซัคสถาน", "KAZAKHSTAN"], "PA": ["ปานามา", "PANAMA"],
    "DO": ["สาธารณรัฐโดมินิกัน", "DOMINICAN REPUBLIC"], "MO": ["มาเก๊า", "MACAU", "MACAO"], "PK": ["ปากีสถาน", "PAKISTAN"],
    "XX": ["อื่นๆ", "อื่น ๆ", "OTHERS", "OTHER", "เงินสด", "CASH", "CASH AND OTHERS", "CASH & OTHERS", "เงินสดและอื่นๆ"],
}
_CT = {}
for k, names in CTRY.items():
    for n in names:
        _CT[re.sub(r"\s+", " ", n.upper()).strip()] = k


def norm(s):
    s = re.sub(r"\(cid:\d+\)", "", s).replace("ต่ำ", "ต")  # ฟอนต์บางแบบ (เช่น SCBAM) ถอดเป็น "ต่ำ" แทน "ต"
    s = re.sub(r"[\uF700-\uF71F\u200B-\u200D\uFEFF]", "", s)
    return re.sub(r"[\s0-9#]", "", THAI_MARKS.sub("", s))


_CTN = {}


def _build_ctn():
    for k, names in CTRY.items():
        for n in names:
            if re.search(r"[\u0E00-\u0E7F]", n): _CTN.setdefault(norm(n), k)


def ctry_code(name):
    if not _CTN: _build_ctn()
    n = re.sub(r"\(cid:\d+\)", "", name).upper().strip(" :-•*")
    n = re.sub(r"\s+", " ", n)
    if n in _CT: return _CT[n]
    k = norm(n)  # ชื่อไทยที่สระ/วรรณยุกต์หายหรือเพี้ยนจากการถอดฟอนต์
    if k and re.search(r"[\u0E00-\u0E7F]", k) and k in _CTN: return _CTN[k]
    n2 = re.sub(r"^(ประเทศ)", "", n).strip()
    if n2 in _CT: return _CT[n2]
    return None


def segments(page, gap=14):
    """แยกข้อความในหน้าเป็นท่อน ๆ ตามบรรทัดและคอลัมน์ [{'t','x0','x1','top'}]"""
    words = page.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False)
    words.sort(key=lambda w: (round(w["top"]), w["x0"]))
    lines = []
    for w in words:
        if lines and abs(lines[-1][0]["top"] - w["top"]) <= 2.5:
            lines[-1].append(w)
        else:
            lines.append([w])
    segs = []
    for ln in lines:
        ln.sort(key=lambda w: w["x0"])
        cur = [ln[0]]
        for w in ln[1:]:
            if w["x0"] - cur[-1]["x1"] > gap:
                segs.append(cur); cur = [w]
            else:
                cur.append(w)
        segs.append(cur)
    out = []
    for s in segs:
        t = " ".join(w["text"] for w in s)
        out.append({"t": t, "n": norm(t), "x0": s[0]["x0"], "x1": s[-1]["x1"], "top": min(w["top"] for w in s),
                    "w": [(w["x0"], w["x1"], w["text"]) for w in s],
                    "size": max(w["bottom"] - w["top"] for w in s)})
    return out


def parse_date(txt):
    t = re.sub(r"\(cid:\d+\)", "", txt)
    m = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{2,4})", t)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100: y += 2500 if y > 50 else 2000
        if y > 2400: y -= 543
        if 1 <= mo <= 12: return f"{y:04d}-{mo:02d}-{d:02d}"
    m = re.search(r"(\d{1,2})\s*(" + "|".join(map(re.escape, sorted(TH_MON, key=len, reverse=True))) + r")\s*(\d{2,4})", t)
    if m:
        d, mo, y = int(m.group(1)), TH_MON[m.group(2)], int(m.group(3))
        if y < 100: y += 2500
        if y > 2400: y -= 543
        return f"{y:04d}-{mo:02d}-{d:02d}"
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", t)
    if m and m.group(2).lower()[:3] in EN_MON:
        return f"{int(m.group(3)):04d}-{EN_MON[m.group(2).lower()[:3]]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", t)
    if m and m.group(1).lower()[:3] in EN_MON:
        return f"{int(m.group(3)):04d}-{EN_MON[m.group(1).lower()[:3]]:02d}-{int(m.group(2)):02d}"
    return None


SKIP_ROW = re.compile(r"(%\s*NAV|% ของ NAV|Holding|holding|ทรัพย|ทรพย|ชื่อหลัก|ชอหลก|ประเทศ\s*%|Country|breakdown|อันดับ|อนดบ|หมายเหตุ|ขอมูล|ข้อมูล|ขอ้ มูล)")
STOP = re.compile(r"(ณ\s*วันที่|ณ\s*วนท|ณ\s*\d|As of|as of|ขอมูลกองทุนหลัก ณ|การลงทุนในกองทุนอื่น|การลงทนในกองทนอน|ค่าธรรมเนียม|คาธรรมเนียม|ค่าธรรมูเนยมู|การจัดสรร|การจดสรร|สัดส่วน|สดสวน|Bloomberg|ISIN)")


def col_rows(segs, start, x_lo, x_hi, max_rows=10, max_dy=220, want="holding"):
    """เก็บแถว 'ชื่อ ... ตัวเลข' ในคอลัมน์ x_lo..x_hi ใต้หัวข้อ start"""
    rows, misses = [], 0
    below = sorted([s for s in segs if s["top"] > start["top"] + 1 and s["top"] < start["top"] + max_dy
                    and s["x0"] >= x_lo - 4 and s["x0"] <= x_hi], key=lambda s: (s["top"], s["x0"]))
    # รวมท่อนที่อยู่บรรทัดเดียวกันในคอลัมน์เดียวกัน (ชื่อกับตัวเลขอาจแยกท่อนกันถ้าเว้นช่องกว้าง)
    merged = []
    for s in below:
        if merged and abs(merged[-1]["top"] - s["top"]) <= 2.5 and s["x0"] - merged[-1]["x1"] < (x_hi - x_lo):
            m = merged[-1]; merged[-1] = dict(m, t=m["t"] + " " + s["t"], x1=s["x1"])
        else:
            merged.append(dict(s))
    pend = ""
    for s in merged:
        t = re.sub(r"\(cid:\d+\)", "", s["t"]).strip()
        if not t: continue
        if rows and STOP.search(t): break
        m = NUM_END.match(t)
        if m and m.group(1).strip() and not re.fullmatch(r"[\d.,\s%-]+", m.group(1)):
            name = (pend + " " + m.group(1)).strip(" .:-•*")
            pend = ""
            name = re.sub(r"^\d{1,2}\s*[.)]\s*", "", name)
            if SKIP_ROW.search(name) and not rows and want == "holding" and len(name) < 30:
                continue
            try: pct = float(m.group(2).replace(",", ""))
            except ValueError: continue
            rows.append([name, pct]); misses = 0
            if len(rows) >= max_rows: break
        else:
            if SKIP_ROW.search(t):
                if rows: misses += 1
                continue
            if rows and len(t) < 60 and not re.search(r"\d", t) and want == "holding" and misses == 0:
                # บรรทัดต่อของชื่อหลักทรัพย์ที่ยาว (ขึ้นบรรทัดใหม่หลังตัวเลข)
                rows[-1][0] = (rows[-1][0] + " " + t).strip()
                misses += 1
                continue
            if not rows and len(t) < 50:
                pend = t if want == "holding" else ""
                continue
            misses += 1
            if misses > 2: break
    return rows


BAD_NAME = re.compile(r"(เงินฝาก|เงนฝาก|หน่วยลงทุน|หนวยลงทุน|หนวยของกองทุน|หน่วยของกองทุน|ดัชนีชี้วัด|ดชั นี|ดัชนี|ความผันผวน|ความผนั ผวน|ค่าเฉลี่ย|^กองทุน$|^กองทนุ$|ทรัพย์สินอื่น|ทรัพยสินอื่น|หนี้สิน|การขาย|การรับซื้อคืน|การสับเปลี่ยน|ธรรมเนียม|Breakdown|breakdown|สัดส่วน|สดสวน|ตราสารอนุพ)")


HDRW = re.compile(r"(NAV|^\(?%\)?$)")


def table_rows(segs, s, max_rows=10):
    """แถวของตารางใต้หัวข้อ s: ใช้หัวตาราง (% NAV) หาขอบคอลัมน์ชื่อกับตัวเลข แล้วเลือกคำตามตำแหน่ง"""
    hdr = [o for o in segs if 4 < o["top"] - s["top"] < 55 and re.search(r"(NAV|%)", o["t"])]
    name_x0, num_x1, start_top = s["x0"] - 15, s["x1"] + 260, s["top"]
    # หัวตาราง = บรรทัดแรกที่มีคำ NAV อยู่ขวาของหัวข้อ (ข้ามบรรทัดของคอลัมน์อื่นที่บังเอิญมีคำ NAV)
    for o in sorted(hdr, key=lambda o: o["top"]):
        if any(HDRW.search(w[2]) and w[1] > s["x0"] + 30 and w[0] > s["x0"] - 60 for w in o["w"]):
            hdr = [h for h in hdr if abs(h["top"] - o["top"]) < 3]; break
    else:
        hdr = []
    if hdr:
        top0 = min(o["top"] for o in hdr)
        navs = sorted([w for o in hdr if abs(o["top"] - top0) < 3 for w in o["w"] if re.search(r"NAV", w[2])], key=lambda w: w[0]) or \
               sorted([w for o in hdr if abs(o["top"] - top0) < 3 for w in o["w"] if HDRW.search(w[2])], key=lambda w: w[0])
        right = [w for w in navs if w[1] > s["x0"] + 30]
        if right:
            num_x1 = right[0][1]
            prev = [w[1] for w in navs if w[1] < right[0][0] - 20]
            name_x0 = max(s["x0"] - 15 if not prev else min(s["x0"] - 15, right[0][0]), (max(prev) + 2) if prev else -1)
            # ชื่อหลักทรัพย์อาจเริ่มซ้ายกว่าหัวข้อ (เช่นหัวข้ออยู่กลางคอลัมน์)
            lab = [w[0] for o in segs if abs(o["top"] - top0) < 3 for w in o["w"]
                   if w[0] > ((max(prev) + 2) if prev else -1) and w[1] < right[0][0] and abs(w[0] - s["x0"]) < 80
                   and not re.search(r"(NAV|%|\*)", w[2])]
            if lab: name_x0 = min(name_x0, min(lab, key=lambda x: abs(x - s["x0"])) - 6)
            start_top = top0
    if not hdr or num_x1 - name_x0 < 100:  # ไม่มีหัวตาราง หรือหัวตารางไม่ใช่หัวคอลัมน์ (เช่น "(% of NAV)" ใต้หัวข้อ): หาคอลัมน์ตัวเลขจากแถวข้างล่าง
        xs = [round(w[1]) for o in segs if 0 < o["top"] - s["top"] < 120 for w in o["w"]
              if re.fullmatch(r"-?\d{1,3}\.\d{1,4}%?", w[2]) and s["x0"] < w[0] < s["x0"] + 420]
        common = sorted({x for x in xs if sum(abs(y - x) <= 3 for y in xs) >= 2})
        if common:
            num_x1 = common[0] + 2; name_x0 = s["x0"] - 45; start_top = s["top"]
    words = sorted([(o["top"], w) for o in segs if start_top + 1 < o["top"] < start_top + 210 for w in o["w"]
                    if w[0] >= name_x0 - 2 and w[1] <= num_x1 + 10], key=lambda x: (round(x[0]), x[1][0]))
    lines = []
    for top, w in words:
        if lines and abs(lines[-1][0] - top) <= 3: lines[-1][1].append(w)
        else: lines.append([top, [w]])
    rows, misses = [], 0
    for top, ln in lines:
        ln.sort(key=lambda w: w[0])
        t = re.sub(r"\(cid:\d+\)", "", " ".join(w[2] for w in ln)).strip()
        if not t: continue
        if rows and STOP.search(t): break
        m = re.match(r"^(.*?)[\s:]*(-?\d{1,3}(?:,\d{3})*\.\d{1,4})\s*%?\s*$", t)
        if m and m.group(1).strip() and not re.fullmatch(r"[\d.,\s%-]+", m.group(1)):
            name = re.sub(r"^(-?\d+(?:\.\d+)?\s+)+", "", m.group(1))
            name = re.sub(r"^\d{1,2}\s*[.)]\s*", "", name).strip(" .:-•*")
            if re.search(r"[A-Za-z]{3}", name):  # ตัดข้อความไทยที่เพี้ยนต่อท้ายชื่อภาษาอังกฤษ
                name = re.sub(r"\s+[\u0E00-\u0E7F][\u0E00-\u0E7F\s]*$", "", name)
            name = re.sub(r"\s*\b(As\s+)?of\s+\d{1,2}/\d{1,2}/\d{2,4}.*$", "", name, flags=re.I)
            name = re.sub(r"\s+[\u0E00-\u0E7F]$", "", name).strip()
            if not rows and SKIP_ROW.search(name) and len(name) < 25: continue
            rows.append([name, float(m.group(2).replace(",", ""))]); misses = 0
            if len(rows) >= max_rows: break
        else:
            if SKIP_ROW.search(t) and not rows: continue
            if rows and misses == 0 and len(t) < 70 and not re.search(r"\d\.\d", t) and not SKIP_ROW.search(t):
                rows[-1][0] = (rows[-1][0] + " " + t).strip(); misses += 1; continue
            if rows:
                misses += 1
                if misses > 1: break
    # ตารางของกอง feeder เอง (ถือกองทุนหลักเกือบทั้งหมด หรือเป็นเงินฝาก) หรือตารางผลตอบแทน: ไม่ใช่
    generic = re.compile(r"(?i)^(inc|corp|corporation|ltd|limited|plc|co|sa|ag|nv|holdings?|group|technology inc|micro devices inc)\.?$")
    if any(r[1] > 60 for r in rows) or sum(bool(generic.match(r[0].strip())) for r in rows) >= 1 or sum(bool(BAD_NAME.search(r[0])) for r in rows) >= max(1, len(rows) // 2):
        return []
    return [r for r in rows if not BAD_NAME.search(r[0])]

def column_bounds(segs, s, width):
    """ประมาณขอบซ้าย-ขวาของคอลัมน์ที่หัวข้อ s อยู่"""
    x_lo = s["x0"]
    # ขอบขวา: ท่อนที่อยู่ทางขวาของหัวข้อในบรรทัดใกล้ ๆ ที่เริ่มห่างออกไป
    rights = [o["x0"] for o in segs if abs(o["top"] - s["top"]) < 60 and o["x0"] > s["x1"] + 10]
    x_hi = min([r for r in rights if r > x_lo + 120] or [width])
    return x_lo, x_hi


def find_master(pdf_path, master_isin=""):
    res = {"top": [], "ctry": [], "asof": None}
    with pdfplumber.open(pdf_path) as pdf:
        # หนังสือชี้ชวนฉบับเต็ม (ไม่ใช่ factsheet): ข้าม · factsheet ที่มีหลายชนิดหน่วยอาจยาว 15-40 หน้า แต่ข้อมูลอยู่ใน 2-3 หน้าแรก
        first = norm((pdf.pages[0].extract_text() or "")[:600])
        if len(pdf.pages) > 20 and "หนงสอชชวนสวนขอมลกองทนรวม" in first:
            res["err"] = "not_factsheet"; return res
        for pi, page in enumerate(pdf.pages[:6]):
            if res["top"] and res["ctry"]: break
            segs = segments(page)
            W = page.width
            # --- Top holdings ของกองทุนหลัก ---
            if not res["top"]:
                # บาง บลจ. (เช่น LH) ใช้หัวข้อทั่วไป "ทรัพย์สินที่ลงทุน 5 อันดับแรก*" แล้วเขียนหมายเหตุว่าเป็นของกองทุนหลัก
                note_master = any("หมายเหต" in o["n"] and "อนดบแรก" in o["n"] and "กองทนหลก" in o["n"] for o in segs)
                for i, s in enumerate(segs):
                    n = s["n"]
                    is_head = "อนดบแรก" in n or ("Top" in s["t"] and ("Holding" in s["t"] or "10" in s["t"] or "5" in s["t"]))
                    is_blk = n.startswith("ขอมลกองทนหลก") and "ณ" not in n and len(n) < 22
                    if not (is_head or is_blk): continue
                    col = [o for o in segs if o["x0"] > s["x0"] - 40 and o["x0"] < s["x0"] + 330]
                    lab = "กองทนหลก" in n or "Master" in s["t"] or any(("กองทนหลก" in o["n"] or "Master" in o["t"]) for o in col
                                                                    if -70 < o["top"] - s["top"] < 210 and o is not s)
                    if "หมายเหต" in n: continue
                    if not lab and not (note_master and is_head): continue
                    rows = table_rows(segs, s)
                    if len(rows) >= 2:
                        res["top"] = rows
                        cand = [o for o in col if -80 < o["top"] - s["top"] < 260 and ("กองทนหลก" in o["n"] or "ณ" in o["t"] or "As of" in o["t"] or "as of" in o["t"])]
                        for o in sorted(cand, key=lambda o: abs(o["top"] - s["top"])):
                            d = parse_date(o["t"])
                            if d: res["asof"] = d; break
                        res["page"] = pi + 1
                        break
            # --- การจัดสรรการลงทุนรายประเทศ ---
            if not res["ctry"]:
                for s in segs:
                    n = s["n"]
                    if not ("การจดสรรการลงทนใน" in n and "ประเทศ" in n) and not re.search(r"(Country|Geographic)", s["t"]):
                        continue
                    near = [o for o in segs if abs(o["top"] - s["top"]) < 30 and abs(o["x0"] - s["x0"]) < 200]
                    labeled = "กองทนหลก" in n or any("กองทนหลก" in o["n"] and "ขอมล" not in o["n"][:3] for o in near if o is not s and abs(o["top"] - s["top"]) < 14)
                    x_lo, x_hi = column_bounds(segs, s, W)
                    rows = col_rows(segs, s, x_lo - 30, x_hi + 40, max_rows=20, max_dy=260, want="ctry")
                    got = []
                    for name, pct in rows:
                        # ชื่อประเทศอาจปนกับข้อความคอลัมน์ข้าง ๆ: ลองคำท้ายสุด 1-4 คำ
                        words = re.sub(r"\(cid:\d+\)", "", name).split()
                        code = None
                        for k in range(min(6, len(words)), 0, -1):
                            code = ctry_code(" ".join(words[-k:]))
                            if code: break
                        if code: got.append([code, pct])
                    if len(got) >= 1 and sum(p for _, p in got) > 30:
                        res["ctry"] = got; res["ctry_labeled"] = bool(labeled)
                        break
    # กันกับดัก: ตารางประเทศที่เป็นแค่ประเทศที่กองทุนหลักจดทะเบียน (เช่น ETF สหรัฐฯ ขึ้นว่า สหรัฐฯ 99%)
    if res["ctry"] and not res.get("ctry_labeled"):
        top = max(res["ctry"], key=lambda r: r[1])
        if top[1] >= 90 and (master_isin[:2] == top[0] or top[0] in ("LU", "IE")):
            res["ctry_dropped"] = res["ctry"]; res["ctry"] = []
    return res


if __name__ == "__main__":
    import sys, json
    print(json.dumps(find_master(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""), ensure_ascii=False, indent=1))
