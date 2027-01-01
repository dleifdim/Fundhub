# -*- coding: utf-8 -*-
"""
ดึงข้อมูล factsheet ของกองทุนรวมทุกกองที่ยังเปิดอยู่ในไทย จาก SEC Open API v2 (api.sec.or.th)
แล้วสร้างไฟล์ข้อมูลให้หน้าเว็บ Factsheet Hub

วิธีใช้ (ต้องมี Python 3.8+ ไม่ต้องติดตั้งอะไรเพิ่ม):
    python fetch_all_funds.py

สคริปต์จะหา API key ตามลำดับนี้:
    1) ตัวเลือก --key-file <ไฟล์>
    2) ตัวแปรแวดล้อม SEC_API_KEY
    3) ไฟล์ sec_api_key.txt ที่อยู่โฟลเดอร์เดียวกับสคริปต์
    4) ถามให้พิมพ์ (ตัวอักษรจะไม่แสดงบนจอ)

ผลลัพธ์อยู่ในโฟลเดอร์ data/ ข้างสคริปต์:
    data/fund_index.js         รายชื่อทุกกองพร้อมตัวเลขหลัก (ใช้แสดงตาราง)
    data/detail/<บลจ.>.js      รายละเอียด factsheet แยกไฟล์ตาม บลจ. (โหลดเมื่อเปิดดูกองทุน)

ข้อมูลที่ดึงแล้วจะเก็บไว้ใน cache/ ถ้ารันสะดุดกลางทาง รันใหม่จะทำต่อจากเดิม
ใช้ --refresh เพื่อดึงใหม่ทั้งหมด
"""
import argparse
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
import getpass
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

BASE = "https://api.sec.or.th"
HERE = os.path.dirname(os.path.abspath(__file__))
NAV_OVERLAP = 30         # ดึง NAV ซ้ำกี่วันก่อนวันล่าสุดที่มี: ก.ล.ต. เปิดข้อมูลไม่ครบทุกวันพร้อมกัน วันที่ข้ามไปจะได้ตามมาเติม
MIN_GAP = 0.07          # SEC ขอให้เว้นอย่างน้อย 60 ms ต่อครั้ง
STATUSES = ("Registered", "IPO")

# endpoint ของ factsheet: ชื่อในไฟล์ -> (path, รองรับ latest, มีระดับชนิดหน่วย)
FACT = {
    "urls":        ("/v2/fund/factsheet/urls", False),
    "risk":        ("/v2/fund/factsheet/risk-spectrum", True),
    "statistics":  ("/v2/fund/factsheet/statistics", True),
    "dividend":    ("/v2/fund/factsheet/dividend-policy", True),
    "fees":        ("/v2/fund/factsheet/fees", True),
    "performance": ("/v2/fund/factsheet/performance", True),
    "allocation":  ("/v2/fund/factsheet/asset-allocation", True),
    "top5":        ("/v2/fund/factsheet/top5-holdings", True),
    "benchmarks":  ("/v2/fund/factsheet/benchmarks", True),
    "minimums":    ("/v2/fund/factsheet/subscription-redemption-minimums", True),
    "periods":     ("/v2/fund/factsheet/subscription-redemption-periods", True),
}
DROP = {"proj_id", "start_date", "end_date", "prospectus_type", "last_upd_date", "fund_class_name", "unique_id"}


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- HTTP
def make_ssl():
    """ใช้ระบบตรวจใบรับรองของ Windows/macOS (truststore) ถ้ามี เพราะ Python เดิมบางเครื่องหาใบรับรองตัวกลางไม่เจอ"""
    import ssl
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT), "truststore (ใบรับรองของระบบ)"
    except ImportError:
        pass
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
        return ctx, "certifi"
    except ImportError:
        return ctx, "ค่าเริ่มต้นของ Python"


SSL_CTX, SSL_MODE = make_ssl()


class Api:
    def __init__(self, key):
        self.key = key
        self.next_slot = 0.0
        self.calls = 0
        self.lock = threading.Lock()

    def get(self, path, params=None):
        q = {k: v for k, v in (params or {}).items() if v not in (None, "")}
        url = BASE + path + ("?" + urllib.parse.urlencode(q) if q else "")
        for attempt in range(8):
            with self.lock:
                now = time.time()
                slot = max(now, self.next_slot)
                self.next_slot = slot + MIN_GAP
                self.calls += 1
            if slot > now:
                time.sleep(slot - now)
            req = urllib.request.Request(url, headers={"Ocp-Apim-Subscription-Key": self.key, "Accept": "application/json",
                                                       "User-Agent": "fund-factsheet-hub/2"})
            try:
                with urllib.request.urlopen(req, timeout=30, context=SSL_CTX) as r:
                    if r.status == 204:
                        return {"items": [], "next_cursor": None}
                    body = r.read()
                    return json.loads(body.decode("utf-8")) if body else {"items": [], "next_cursor": None}
            except urllib.error.HTTPError as e:
                if e.code == 204:
                    return {"items": [], "next_cursor": None}
                if e.code in (401, 403):
                    sys.exit(f"\nAPI key ใช้ไม่ได้ (HTTP {e.code}) ตรวจว่า key ถูกต้องและสมัครใช้ Fund API แล้ว")
                if e.code == 400:
                    raise ValueError(f"HTTP 400 {path} {q}")
                if e.code in (421, 429):
                    s = float(e.headers.get("Retry-After") or 30)
                    log(f"  ถึงโควตาการเรียก รอ {s:.0f} วินาที…")
                    time.sleep(s + 1)
                    continue
                if e.code == 404:
                    return {"items": [], "next_cursor": None}
                try:
                    body = e.read()[:300].decode("utf-8", "replace").strip()
                except Exception:
                    body = ""
                log(f"  เซิร์ฟเวอร์ตอบ HTTP {e.code} {body} · ลองใหม่ครั้งที่ {attempt + 1}/8…")
                time.sleep(min(60, 2 ** attempt))
            except Exception as e:
                log(f"  เชื่อมต่อไม่ได้: {type(e).__name__}: {getattr(e, 'reason', e)} · ลองใหม่ครั้งที่ {attempt + 1}/8…")
                time.sleep(min(60, 2 ** attempt))
        raise RuntimeError(f"เรียก {url} ไม่สำเร็จหลายครั้ง")

    def pages(self, path, params=None, label=""):
        p = dict(params or {}, page_size=100)
        cur, n, pg = "", 0, 0
        while True:
            p["next_cursor"] = cur
            d = self.get(path, p)
            items = d.get("items") or []
            n += len(items)
            pg += 1
            yield from items
            if label and pg % 25 == 0:
                log(f"    {label}: {n:,} แถว…")
            cur = d.get("next_cursor") or ""
            if not cur or not items:
                break


# ---------------------------------------------------------------- cache
class Cache:
    def __init__(self, root, refresh):
        self.root = root
        self.refresh = refresh
        os.makedirs(os.path.join(root, "proj"), exist_ok=True)

    def path(self, name):
        return os.path.join(self.root, name + ".json")

    def load(self, name):
        p = self.path(name)
        if self.refresh or not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def save(self, name, data):
        p = self.path(name)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, p)


# ---------------------------------------------------------------- fetch
def fetch_all(api, cache):
    amcs = cache.load("amcs")
    if amcs is None:
        log("• ดึงรายชื่อ บลจ.")
        amcs = list(api.pages("/v2/fund/general-info/amcs"))
        cache.save("amcs", amcs)
    log(f"  {len(amcs)} บลจ.")

    profiles = cache.load("profiles")
    if profiles is None:
        profiles = []
        for s in STATUSES:
            log(f"• ดึงรายชื่อกองทุนสถานะ {s}")
            profiles += list(api.pages("/v2/fund/general-info/profiles", {"fund_status": s}, label="profiles"))
        cache.save("profiles", profiles)
    projs = sorted({p["proj_id"] for p in profiles if p.get("proj_id")})
    log(f"  {len(projs):,} โครงการ / {len(profiles):,} ชนิดหน่วย")
    want = set(projs)

    specs = cache.load("specifications")
    if specs is None:
        log("• ดึงลักษณะพิเศษของกองทุน (SSF / RMF / FIF ฯลฯ)")
        try:
            specs = [r for r in api.pages("/v2/fund/general-info/specifications", label="specifications") if r.get("proj_id") in want]
        except ValueError:
            specs = per_project(api, cache, "specifications", "/v2/fund/general-info/specifications", projs, False)
        cache.save("specifications", specs)

    fact = {}
    for name, (path, has_latest) in FACT.items():
        rows = cache.load(name)
        if rows is None:
            log(f"• ดึง {name}")
            rows = None
            try:
                params = {"latest": "true"} if has_latest else {}
                rows = [r for r in api.pages(path, params, label=name) if r.get("proj_id") in want]
                cover = len({r["proj_id"] for r in rows}) / max(1, len(projs))
                if cover < 0.3:
                    log(f"  ดึงแบบรวมได้แค่ {cover:.0%} ของกองทุน เปลี่ยนเป็นดึงทีละกอง")
                    rows = None
            except ValueError:
                log("  ดึงแบบรวมไม่ได้ เปลี่ยนเป็นดึงทีละกอง")
            if rows is None:
                rows = per_project(api, cache, name, path, projs, has_latest)
            cache.save(name, rows)
        fact[name] = latest_only(rows)
        log(f"  {name}: {len(fact[name]):,} แถว ({len({r['proj_id'] for r in fact[name]}):,} กอง)")
    return amcs, profiles, specs, fact


def per_project(api, cache, name, path, projs, has_latest):
    part = os.path.join(cache.root, "proj", name + ".jsonl")
    done, rows = set(), []
    if os.path.exists(part) and not cache.refresh:
        with open(part, encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                done.add(d["p"])
                rows += d["rows"]
    todo = [p for p in projs if p not in done]
    t0 = time.time()
    with open(part, "a", encoding="utf-8") as f:
        for i, pid in enumerate(todo, 1):
            params = {"proj_id": pid}
            if has_latest:
                params["latest"] = "true"
            got = list(api.pages(path, params))
            rows += got
            f.write(json.dumps({"p": pid, "rows": got}, ensure_ascii=False) + "\n")
            if i % 100 == 0 or i == len(todo):
                eta = (time.time() - t0) / i * (len(todo) - i)
                log(f"    {name}: {i:,}/{len(todo):,} กอง · เหลืออีกราว {eta / 60:.0f} นาที")
    return rows


def latest_only(rows):
    """เก็บเฉพาะ factsheet ฉบับล่าสุดของแต่ละกอง (เผื่อ API ส่งฉบับเก่ามาด้วย)"""
    best = {}
    for r in rows:
        k = r.get("proj_id")
        s = r.get("start_date") or ""
        if r.get("end_date") is None and s >= best.get(k, ""):
            best[k] = s
    if not best:
        for r in rows:
            k, s = r.get("proj_id"), r.get("start_date") or ""
            if s >= best.get(k, ""):
                best[k] = s
    return [r for r in rows if (r.get("start_date") or "") == best.get(r.get("proj_id"), "")]


# ---------------------------------------------------------------- classify
TYPES = [
    ("mm", "กองทุนตลาดเงิน"),
    ("bond_th", "ตราสารหนี้ในประเทศ"),
    ("bond_fif", "ตราสารหนี้ต่างประเทศ"),
    ("eq_th", "หุ้นไทย"),
    ("eq_fif", "หุ้นต่างประเทศ"),
    ("mixed", "ผสม / จัดสรรสินทรัพย์"),
    ("prop", "อสังหาฯ และโครงสร้างพื้นฐาน"),
    ("cmdty", "ทองคำและสินค้าโภคภัณฑ์"),
    ("other", "ทางเลือก / อื่นๆ"),
]
FOREIGN_WORDS = r"(ต่างประเทศ|\bFIF\b|FEEDER|ฟีดเดอร์|GLOBAL|โกลบอล|WORLD|เวิลด์|INTERNATIONAL|ASIA|เอเชีย|EUROPE|ยุโรป|JAPAN|ญี่ปุ่น|CHINA|จีน|INDIA|อินเดีย|VIETNAM|เวียดนาม|KOREA|เกาหลี|TAIWAN|ไต้หวัน|U\.?S\.?A?\b|AMERICA|อเมริกา|สหรัฐ|NASDAQ|S&P ?500|EMERGING|เกิดใหม่|LATAM|BRAZIL|INDONESIA|ASEAN|อาเซียน|GERMAN|เยอรมัน|NIKKEI)"


def classify(prof, spec_txt, alloc_txt, top_txt, risk=None):
    pol = (prof.get("policy_desc") or "")
    names = " ".join(str(prof.get(k) or "") for k in ("proj_name_th", "proj_name_en", "proj_abbr_name"))
    allt = (pol + " " + spec_txt + " " + names).upper()
    flag = str(prof.get("invest_country_flag") or "")
    if flag == "1":          # ก.ล.ต.: ลงทุนต่างประเทศเป็นหลัก
        foreign = True
    elif flag == "3":        # ลงทุนในประเทศ
        foreign = False
    else:                    # 4 = ทั้งในและต่างประเทศ / ไม่ระบุ: ดูจากลักษณะพิเศษและชื่อ
        foreign = bool(prof.get("feederfund_master_fund")) or bool(re.search(r"ต่างประเทศ|\bFIF\b|FEEDER|ฟีดเดอร์", spec_txt.upper())) or bool(re.search(FOREIGN_WORDS, names.upper()))
    # กองทุนตลาดเงินจริงมีความเสี่ยงระดับ 1–2 เท่านั้น (นโยบายกองอื่นอาจแค่ "กล่าวถึง" ตราสารตลาดเงิน)
    mm_ok = risk is None or risk <= 2
    if mm_ok and re.search(r"ตลาดเงิน|MONEY ?MARKET", allt):
        return "mm"
    if re.search(r"LEVERAGE|INVERSE|SET ?50|SET50|SET ?100|ดัชนี SET", names.upper()) and not re.search(r"ตราสารหนี้|BOND", names.upper()):
        return "eq_fif" if foreign else "eq_th"
    if re.search(r"ทองคำ|GOLD|น้ำมัน|OIL|COMMODIT|สินค้าโภคภัณฑ์|SILVER|เงิน \(SILVER\)", allt) and not re.search(r"ผสม|MIXED|ตราสารทุน|EQUITY", pol.upper()):
        return "cmdty"
    if re.search(r"อสังหา|REIT|PROPERTY|โครงสร้างพื้นฐาน|INFRA", allt) and not re.search(r"ตราสารแห่งหนี้|ตราสารหนี้", pol):
        return "prop"
    if re.search(r"ตราสารแห่งหนี้|ตราสารหนี้|FIXED ?INCOME|BOND|DEBT", pol.upper()):
        return "bond_fif" if foreign else "bond_th"
    if re.search(r"ตราสารทุน|EQUITY", pol.upper()):
        return "eq_fif" if foreign else "eq_th"
    if re.search(r"ผสม|MIXED|ALLOCATION|BALANCED", pol.upper()):
        return "mixed"
    if re.search(r"ทรัพย์สินทางเลือก|ALTERNATIVE|HEDGE|STRUCTURED|AUTOCALL|DERIVATIVE", allt):
        return "other"
    # ไม่มี policy: เดาจากสัดส่วนสินทรัพย์
    a = (alloc_txt + " " + top_txt).upper()
    if mm_ok and re.search(r"เงินฝาก|DEPOSIT", a) and not re.search(r"หุ้น|EQUITY", a):
        return "mm"
    if re.search(r"พันธบัตร|หุ้นกู้|BOND", a):
        return "bond_fif" if foreign else "bond_th"
    if re.search(r"หุ้น|EQUITY|ตราสารทุน", a):
        return "eq_fif" if foreign else "eq_th"
    return "other"


def tax_tag(code, spec_txt, names, incentive=""):
    t = (incentive + " " + spec_txt).upper()
    c = code.upper()
    if re.search(r"ไทยเพื่อความยั่งยืนแบบพิเศษ|THAIESGX|THAI ESGX", t) or re.search(r"THAIESGX|TESGX", c):
        return "ThaiESGX"
    if re.search(r"THAI ?ESG|THAILAND ESG|\bTESG\b|ไทยเพื่อความยั่งยืน", t) or re.search(r"THAIESG|TESG", c):
        return "ThaiESG"
    if re.search(r"SUPER SAVINGS|\bSSF\b|เพื่อการออม", t) or re.search(r"SSF", c):
        return "SSF"
    if re.search(r"RETIREMENT MUTUAL FUND|\bRMF\b|เพื่อการเลี้ยงชีพ", t) or re.search(r"RMF", c):
        return "RMF"
    if re.search(r"\bLTF\b|LONG TERM EQUITY|หุ้นระยะยาว", t) or re.search(r"LTF", c):
        return "LTF"
    return ""


def master_key(name):
    """ทำชื่อกองทุนหลักให้เทียบกันได้ (ตัดคำว่า กองทุน, ชนิดหน่วย, วงเล็บ)"""
    n = str(name or "").upper()
    n = re.sub(r"\([^)]*\)", " ", n)
    n = re.sub(r"^กองทุน\s*", "", n.strip())
    n = re.sub(r"\b(CLASS|SHARE CLASS|SHARES?|ACC|DIST|USD|UCITS|INC|ACCUMULATION|DISTRIBUTION)\b.*$", " ", n)
    n = re.sub(r"[^A-Z0-9ก-๙&]+", " ", n).strip()
    return n


STYLE = {"AM": "เชิงรุก", "AN": "เชิงรุก", "PM": "อิงดัชนี", "PN": "อิงดัชนี", "IM": "อิงดัชนี", "IN": "อิงดัชนี",
         "LM": "Leveraged ETF", "LN": "Leveraged ETF", "BH": "ซื้อและถือ (Buy & Hold)", "SM": "เชิงกลยุทธ์ (Smart Beta)", "OT": "อื่นๆ"}


# ---------------------------------------------------------------- build
def num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def period_key(p):
    s = re.sub(r"\s+", "", str(p or "")).upper()
    if re.search(r"YTD|YEARTODATE", s):
        return "YTD"
    if re.search(r"SINCE|INCEPTION", s):
        return "SI"
    m = re.match(r"^(\d+)(MONTH|M|YEAR|Y)", s)
    if m:
        return m.group(1) + ("M" if m.group(2).startswith("M") else "Y")
    return s


def is_fund_return(desc):
    d = str(desc or "")
    return not re.search(r"ผันผวน|volatil|ตัวชี้วัด|benchmark|เฉลี่ย|average|peer|percentile|เปอร์เซ็นไทล์", d, re.I)


GENERIC_CLASS = {"", "MAIN", "MAIN CLASS", "-", "N/A", "NA", "NONE", "NULL", "ไม่มี"}


def is_generic(c):
    return str(c or "").strip().upper() in GENERIC_CLASS


def clean(r):
    return {k: v for k, v in r.items() if k not in DROP and v not in (None, "")}


def for_class(rows, cls, n_classes):
    """แถวของชนิดหน่วยนี้: ถ้า API ระบุชนิดหน่วยให้กรอง ไม่งั้นใช้ของทั้งโครงการ"""
    if not rows:
        return []
    tagged = [r for r in rows if r.get("fund_class_name")]
    if not tagged:
        return rows
    if cls:
        mine = [r for r in tagged if str(r["fund_class_name"]).strip().upper() == cls.strip().upper()]
        if mine:
            return mine + [r for r in rows if not r.get("fund_class_name")]
    if n_classes <= 1:
        return rows
    return [r for r in rows if not r.get("fund_class_name")]


def build(amcs, profiles, specs, fact, out):
    amc_name = {a["unique_id"]: a.get("comp_name_th") or a.get("comp_name_en") or a["unique_id"] for a in amcs}
    amc_short = {a["unique_id"]: short_amc(a) for a in amcs}
    by = {k: defaultdict(list) for k in fact}
    for k, rows in fact.items():
        for r in rows:
            by[k][r["proj_id"]].append(r)
    spec_by = defaultdict(list)
    for s in specs:
        spec_by[s["proj_id"]].append(s)
    classes_per_proj = defaultdict(set)
    for p in profiles:
        classes_per_proj[p["proj_id"]].add("" if is_generic(p.get("fund_class_name")) else p["fund_class_name"])

    seen, index, details, targets = set(), [], defaultdict(dict), []
    mi_path = os.path.join(BUILT.get("cache_root", ""), "master_isin.json")
    master_isin = json.load(open(mi_path, encoding="utf-8")) if os.path.exists(mi_path) else {}
    master_isin = fill_master_isin(master_isin, profiles)
    ca_path = os.path.join(BUILT.get("cache_root", ""), "country_alloc.json")
    country_alloc = json.load(open(ca_path, encoding="utf-8")) if os.path.exists(ca_path) else {}
    perf_types = []
    pt_idx = {}
    # ถ้าโครงการเดียวกันมีทั้ง IPO และ Registered ให้ใช้แถวแรก
    for prof in sorted(profiles, key=lambda p: (p.get("proj_id") or "", p.get("fund_class_name") or "")):
        pid = prof["proj_id"]
        cls = (prof.get("fund_class_name") or "").strip()
        abbr = (prof.get("proj_abbr_name") or "").strip()
        # กองที่ไม่มีชนิดหน่วย ก.ล.ต. ใส่ชื่อชนิดหน่วยเป็น "main" ให้ใช้ชื่อย่อกองทุนแทน
        code = abbr if is_generic(cls) else cls
        code = code or abbr or pid
        key = (pid, code)
        if key in seen:
            continue
        seen.add(key)
        if any(r[0] == code for r in index):
            code = f"{code} ({pid})"
        n_cls = len(classes_per_proj[pid])
        sp = for_class(spec_by[pid], cls, n_cls)
        spec_txt = " ".join(str(s.get("spec_desc") or "") for s in sp)
        fs = {k: [clean(r) for r in for_class(by[k][pid], cls, n_cls)] for k in fact}
        alloc_txt = " ".join(str(r.get("asset_name") or "") for r in fs["allocation"])
        top_txt = " ".join(str(r.get("asset_name") or "") for r in fs["top5"])
        names = " ".join(str(prof.get(k) or "") for k in ("proj_name_th", "proj_name_en", "proj_abbr_name"))
        tax = tax_tag(code, spec_txt, names, prof.get("fund_class_tax_incentive_type") or "")
        risk = None
        if fs["risk"]:
            m = re.search(r"\d+", str(fs["risk"][0].get("risk_spectrum") or ""))
            risk = int(m.group()) if m else None
            if risk == 81:
                risk = 8
        typ = classify(prof, spec_txt, alloc_txt, top_txt, risk)
        rets = {}
        for r in fs["performance"]:
            if is_fund_return(r.get("performance_type_desc")):
                v = num(r.get("performance_value"))
                if v is not None:
                    rets[period_key(r.get("reference_period"))] = v
        ter = None
        for r in fs["fees"]:
            if re.search(r"รวมทั้งหมด|total", str(r.get("fee_type_desc") or ""), re.I):
                ter = num(r.get("actual_value")) if num(r.get("actual_value")) is not None else num(r.get("rate"))
        if ter is not None and ter <= 0:   # 0% = กองใหม่/ยังไม่ได้รายงาน ไม่ใช่ค่าใช้จ่ายจริง
            ter = None
        div = str((fs["dividend"][0].get("dividend_policy") if fs["dividend"] else "") or "").strip()
        div = {"N": "ไม่จ่าย", "Y": "จ่าย"}.get(div.upper(), div)
        pdf = (fs["urls"][0].get("pdf_factsheet") if fs["urls"] else "") or ""
        rt = str(prof.get("proj_retail_type") or "")
        inst = 1 if (rt and rt != "R") else 0
        term = 1 if str(prof.get("proj_term_flag") or "").upper() == "Y" else 0
        nofs = 0 if any(fs[k] for k in ("urls", "performance", "fees", "dividend")) else 1
        master = (prof.get("feederfund_master_fund") or "").strip()
        amc = prof.get("unique_id") or "?"
        hp = str(prof.get("exchange_rate_protection_policy") or "")
        hedge = "full" if re.search(r"ทั้งหมด|fully", hp, re.I) else "dyn" if re.search(r"ดุลยพินิจ|dynamic", hp, re.I) else \
            "none" if re.search(r"ไม่ป้องกัน|unhedged", hp, re.I) else "class" if "ชนิดหน่วย" in hp else ""
        if hedge == "class":
            hedge = "none" if re.search(r"UH|UNHEDGE", code, re.I) else "class"
        ms = prof.get("management_style") or ""
        style = "idx" if ms in ("PM", "PN", "IM", "IN") else "act" if ms in ("AM", "AN") else "oth" if ms else ""
        notes = []
        for r in fs["fees"]:
            n = r.pop("fee_other_desc", None)
            if n and n not in notes:
                notes.append(n)
        index.append([code, pid, prof.get("proj_name_th") or "", prof.get("proj_name_en") or "", amc, typ, tax, risk,
                      rets.get("1Y"), rets.get("YTD"), rets.get("3Y"), ter, div, pdf,
                      1 if prof.get("fund_status") == "IPO" else 0, inst, term, nofs, master, master_key(master), hedge, style, 0, prof.get("fund_class_isin_code") or "", (master_isin.get(pid) or {}).get("isin", "")])
        targets.append((code, pid, cls, not (inst or nofs)))
        perf = []
        perf_date = ""
        for r in fs["performance"]:
            d = str(r.get("end_date") or r.get("as_of_date") or r.get("asof_date") or "")[:10]
            if d > perf_date:
                perf_date = d
        for r in fs.pop("performance"):
            t = r.get("performance_type_desc") or ""
            if t not in pt_idx:
                pt_idx[t] = len(perf_types)
                perf_types.append(t)
            perf.append([pt_idx[t], r.get("reference_period") or "", r.get("performance_value")])
        details[bucket(pid)][code] = {
            "p": pid, "c": "" if is_generic(cls) else cls, "en": prof.get("proj_name_en") or "", "abbr": prof.get("proj_abbr_name") or "",
            "policy": prof.get("policy_desc") or "", "style": prof.get("management_style") or "",
            "init": prof.get("init_date") or "", "status": prof.get("fund_status") or "",
            "master": master, "perf_date": perf_date, "hedge": prof.get("exchange_rate_protection_policy") or "", "fee_notes": notes, "isin": prof.get("fund_class_isin_code") or "", "m_isin": master_isin.get(pid) or None, "ctry": (country_alloc.get(pid) or {}).get("rows") and country_alloc.get(pid) or None,
            "style_th": STYLE.get(prof.get("management_style") or "", ""), "regis": prof.get("regis_date") or "",
            "term_len": " ".join(f"{v} {u}" for v, u in ((prof.get("proj_term_year"), "ปี"), (prof.get("proj_term_month"), "เดือน"), (prof.get("proj_term_day"), "วัน")) if v) if term else "",
            "retail": rt, "country": str(prof.get("invest_country_flag") or ""),
            "specs": sorted({s.get("spec_desc") for s in sp if s.get("spec_desc")}),
            "perf": perf, **{k: v for k, v in fs.items() if v},
        }

    os.makedirs(os.path.join(out, "detail"), exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta = {"generated_at": now, "source": "SEC Open API v2 (api.sec.or.th)", "count": len(index),
            "amcs": {k: [amc_short.get(k, k), amc_name.get(k, k)] for k in sorted({r[4] for r in index})},
            "types": TYPES, "perf_types": perf_types, "buckets": BUCKETS,
            "cols": ["code", "proj_id", "name_th", "name_en", "amc", "type", "tax", "risk", "ret1y", "ytd", "ret3y", "ter", "div", "pdf", "ipo", "inst", "term", "nofs", "master", "mkey", "hedge", "style", "nav", "isin", "misin"]}
    BUILT.update(meta=meta, index=index, targets=targets, out=out)
    write_js(os.path.join(out, "fund_index.js"), "window.FUND_INDEX = ", {"meta": meta, "rows": index})
    for f in os.listdir(os.path.join(out, "detail")):
        if f.endswith(".js"):
            os.remove(os.path.join(out, "detail", f))
    for b, d in details.items():
        write_js(os.path.join(out, "detail", b + ".js"), f"window.FUND_DETAIL && window.FUND_DETAIL({json.dumps(b)}, ", d, ");")
    size = sum(os.path.getsize(os.path.join(out, "detail", f)) for f in os.listdir(os.path.join(out, "detail")))
    log(f"\n✓ เขียน {len(index):,} กองทุน จาก {len(meta['amcs'])} บลจ.  (รายละเอียดรวม {size / 1e6:.1f} MB)")
    log(f"  ไฟล์อยู่ที่ {out}")
    cnt = defaultdict(int)
    for r in index:
        cnt[r[5]] += 1
    for k, lab in TYPES:
        log(f"  {lab:<32} {cnt[k]:>5}")


BUCKETS = 256   # ไฟล์เล็กลง เปิดหน้ากองโหลดเร็วขึ้น (หน้าเว็บอ่านจำนวนจาก meta.buckets)


def bucket(pid):
    """แบ่งไฟล์รายละเอียดเป็น BUCKETS ไฟล์ตามรหัสโครงการ (หน้าเว็บคำนวณแบบเดียวกัน)"""
    h = 0
    for ch in pid:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return "b%02d" % (h % BUCKETS)


BUILT = {}


def fill_master_isin(mi, profiles):
    """กอง feeder ที่พอร์ตไม่มี ISIN: ยืม ISIN จากกองอื่นที่ลงทุนในกองหลักชื่อเดียวกัน (ถ้าทุกกองตรงกันเป็นตัวเดียว)"""
    ok = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
    key_of = {p["proj_id"]: master_key(p.get("feederfund_master_fund")) for p in profiles if p.get("feederfund_master_fund")}
    seen = defaultdict(set)
    manual = {}
    mf = os.path.join(HERE, "master_isin_manual.csv")   # ใส่เองได้: master_fund,isin (หนึ่งบรรทัดต่อกองหลัก)
    if os.path.exists(mf):
        import csv
        with open(mf, encoding="utf-8-sig") as fh:
            for row in csv.reader(fh):
                if len(row) >= 2 and ok.match(row[1].strip().upper()):
                    manual[master_key(row[0])] = row[1].strip().upper()
    for pid, v in mi.items():
        if v and ok.match(str(v.get("isin") or "")) and key_of.get(pid):
            seen[key_of[pid]].add(v["isin"])
    out = dict(mi)
    for pid, k in key_of.items():
        v = out.get(pid)
        if (not v or not ok.match(str(v.get("isin") or ""))) and manual.get(k):
            out[pid] = {"isin": manual[k], "name": "", "pct": None, "asof": "", "manual": True}
        elif (not v or not ok.match(str(v.get("isin") or ""))) and len(seen.get(k, ())) == 1:
            out[pid] = {"isin": next(iter(seen[k])), "name": "", "pct": None, "asof": "", "borrowed": True}
    return out


# ---------------------------------------------------------------- NAV / dividends
def norm_cls(x):
    return re.sub(r"\s+", "", str(x or "")).upper()


def not_mine(d, mine, sibs):
    """NAV วันที่ d เป็นค่าของชนิดหน่วยอื่นหรือไม่: เท่ากับชนิดหน่วยอื่นพอดี ทั้งที่วันก่อนหน้าไม่เท่ากัน ถ้าใช่ ลบจาก mine"""
    for s in sibs:
        if s.get(d) == mine[d]:
            prev = max((x for x in s if x < d and x in mine), default=None)
            if prev and s[prev] != mine[prev]:
                del mine[d]
                return True
    return False


BACKFILL_SEC = int(float(os.environ.get("BACKFILL_MIN", "40")) * 60)   # เวลาสูงสุดต่อรอบสำหรับดึง NAV เก่าก่อนข้อมูลเดิม ที่เหลือทำต่อรอบถัดไป


def fetch_nav(api, cache, targets, years):
    """NAV รายวันของชนิดหน่วยที่เปิดขายทั่วไป เก็บใน cache/nav/ และดึงเพิ่มเฉพาะวันที่ยังไม่มีในรอบถัดไป"""
    root = os.path.join(cache.root, "nav")
    os.makedirs(root, exist_ok=True)
    today = date.today()
    start_all = (today - timedelta(days=int(365.25 * years) + 7)).isoformat()
    jobs = [(code, pid, cls) for code, pid, cls, vis in targets if vis]
    n_cls = defaultdict(int)
    names_of = defaultdict(set)   # ชื่อชนิดหน่วยทั้งหมดของแต่ละโครงการ ใช้กันไม่ให้หยิบ NAV ของชนิดหน่วยอื่น
    for _c, _p, _cl, _v in targets:
        n_cls[_p] += 1
        names_of[_p].update({norm_cls(_c), norm_cls(_cl)} - {""})
    lock, fails, nfail = threading.Lock(), [], [0]
    wrong, odd, doubt = [], [], defaultdict(dict)
    nfill, nnew = [0], [0]
    nav_keys = []
    aum_file = os.path.join(root, "_aum.json")
    try:
        with open(aum_file, encoding="utf-8") as fh:
            aums = json.load(fh)
    except Exception:
        aums = {}
    full_file = os.path.join(root, f"_backfill_{int(years)}y.json")
    try:
        with open(full_file, encoding="utf-8") as fh:
            full_set = set(json.load(fh))
    except Exception:
        full_set = set()
    nback, t_start = [0], time.time()
    log(f"• ดึง NAV ย้อนหลัง {years} ปี ของ {len(jobs):,} ชนิดหน่วย (ครั้งแรกนาน ครั้งต่อไปดึงเฉพาะวันใหม่)")
    # ครั้งเดียว: ลบไฟล์ NAV ที่อาจรวมหลายชนิดหน่วยปนกัน (กองชนิดเดียว "main" หรือกองที่ต้องขอทั้งโครงการ) แล้วดึงใหม่
    marker = os.path.join(root, "_v3_clean.done")
    if not os.path.exists(marker):
        probe_since = (today - timedelta(days=45)).isoformat()

        def probe(job):
            code, pid, cls = job
            f = os.path.join(root, safe(pid) + "__" + safe(cls or "main") + ".json")
            if not os.path.exists(f):
                return 0
            if not is_generic(cls):
                try:
                    if next(iter(api.pages("/v2/fund/daily-info/nav", {"proj_id": pid, "fund_class_name": cls, "start_nav_date": probe_since, "end_nav_date": today.isoformat()})), None):
                        return 0
                except Exception:
                    return 0
            os.remove(f)
            return 1

        with ThreadPoolExecutor(max_workers=8) as ex:
            removed = sum(ex.map(probe, jobs))
        log(f"  ล้างข้อมูล NAV ที่อาจปนกันหลายชนิดหน่วย {removed:,} ไฟล์ (จะดึงใหม่ทั้งหมด)")
        open(marker, "w").close()
    # ครั้งเดียว (รอบ 2): ชนิดหน่วยที่ชื่อเป็นส่วนต้นของชื่อชนิดหน่วยอื่นในโครงการเดียวกัน (เช่น "KKP PLUS" กับ "KKP PLUS-F")
    # ก.ล.ต. ส่ง NAV ของชนิดหน่วยอื่นปนมาด้วย ข้อมูลเก่าจึงปนกัน: ลบแล้วดึงใหม่ (ตอนนี้แยกตามชื่อชนิดหน่วยแล้ว)
    marker2 = os.path.join(root, "_v4_prefix_clean.done")
    if not os.path.exists(marker2):
        names = defaultdict(set)
        for _c, _p, _cl, _v in targets:
            names[_p].update({norm_cls(_c), norm_cls(_cl)} - {""})
        removed = 0
        for code, pid, cls in jobs:
            mine = {norm_cls(code), norm_cls(cls)} - {""}
            if any(o not in mine and any(o.startswith(m) for m in mine) for o in names[pid]):
                f = os.path.join(root, safe(pid) + "__" + safe(cls or "main") + ".json")
                if os.path.exists(f):
                    os.remove(f)
                    removed += 1
        log(f"  ล้างข้อมูล NAV ของชนิดหน่วยที่ชื่อซ้อนกับชนิดหน่วยอื่น {removed:,} ไฟล์ (จะดึงใหม่ทั้งหมด)")
        open(marker2, "w").close()

    def one(job):
        code, pid, cls = job
        f = os.path.join(root, safe(pid) + "__" + safe(cls or "main") + ".json")
        fid = os.path.basename(f)
        old = []
        if os.path.exists(f):
            with open(f, encoding="utf-8") as fh:
                old = json.load(fh)
        # ถอยไปขอซ้ำช่วงสั้นๆ เสมอ: บางครั้ง ก.ล.ต. ส่งวันใหม่กว่ามาก่อนวันที่ยังขาด ถ้าขอเฉพาะหลังวันล่าสุด วันที่ขาดจะหายถาวร
        since = max(start_all, (date.fromisoformat(old[-1][0]) - timedelta(days=NAV_OVERLAP)).isoformat()) if old else start_all
        # ย้อนหลังเพิ่ม: ไฟล์เดิมเริ่มหลังวันเริ่มที่ต้องการ (เช่นเคยเก็บแค่ 5 ปี) ดึงช่วงที่ขาดก่อนหน้า ทีละส่วนตามเวลาที่กำหนดต่อรอบ
        back = bool(old) and fid not in full_set and old[0][0] > (date.fromisoformat(start_all) + timedelta(days=20)).isoformat() \
            and time.time() - t_start < BACKFILL_SEC
        rows = {}
        ncode, ncls = norm_cls(code), norm_cls(cls)
        others = names_of[pid] - {ncode, ncls}
        my_aum = [None]

        def pull(since, use_cls, until=None):
            """ดึงตั้งแต่ since แยกแถวตามชนิดหน่วยเสมอ แล้วเลือกเฉพาะชนิดหน่วยนี้ (ไม่รวมหลายชนิดหน่วยเป็นเส้นเดียว)"""
            per = defaultdict(dict)
            aum = {}
            end = until or today.isoformat()
            for _ in range(80):
                params = {"proj_id": pid, "start_nav_date": since, "end_nav_date": end}
                if use_cls:
                    params["fund_class_name"] = use_cls
                got = 0
                for r in api.pages("/v2/fund/daily-info/nav", params):
                    rc = norm_cls(r.get("fund_class_name") or r.get("class_abbr_name") or "")
                    v = num(r.get("last_val"))
                    d = str(r.get("nav_date") or "")[:10]
                    if not nav_keys:
                        nav_keys.append(sorted(r.keys()))
                    na = num(r.get("net_asset") or r.get("net_asset_value") or r.get("total_net_asset"))
                    if na and d and d >= aum.get(rc, ("", 0))[0]:
                        aum[rc] = (d, na)
                    if v and d and d not in per[rc]:
                        per[rc][d] = v
                        got += 1
                if not got:
                    break
                last = max(max(x) for x in per.values() if x)
                nxt = (date.fromisoformat(last) + timedelta(days=1)).isoformat()
                if nxt <= since or nxt > end:
                    break
                since = nxt
            per = {k: v for k, v in per.items() if v}
            if not per:
                return False
            seen_cls.update(k for k in per if k)
            keys = list(per)
            pick = None
            for want in (ncls, ncode):
                if want and want in per:
                    pick = want
                    break
            if pick is None:
                named = [k for k in keys if k]
                if len(keys) == 1:
                    # ก.ล.ต. เปิด NAV ของวันใหม่ทีละชนิดหน่วย เหลือชื่อเดียวจึงอาจเป็นชนิดหน่วยอื่น: ห้ามหยิบมาใช้
                    if keys[0] not in others:
                        pick = keys[0]
                        if n_cls[pid] > 1:
                            with lock:
                                odd.append(f"{code} ← {pick or '(ไม่มีชื่อ)'}")
                else:
                    pre = [k for k in named if k not in others and ncode and (k.startswith(ncode) or ncode.startswith(k))]
                    if len(pre) == 1:
                        pick = pre[0]
                    elif "" in per and not named:
                        pick = ""
            if pick is None:
                return False   # มีหลายชนิดหน่วยและเลือกไม่ได้: ไม่เดา
            rows.update(per[pick])
            if pick in aum:
                my_aum[0] = max(my_aum[0] or ("", 0), aum[pick])
                with lock:
                    if aum[pick][0] >= (aums.get(fid) or [""])[0]:   # ก.ล.ต. อาจตอบข้อมูลเก่ากว่ารอบก่อน อย่าถอยหลัง
                        aums[fid] = [aum[pick][0], aum[pick][1]]
            return True

        seen_cls = set()
        generic = is_generic(cls)
        ok = False
        if since <= today.isoformat():
            # 1) ตามชื่อชนิดหน่วย (กองชนิดเดียวที่ชื่อ "main" ไม่ต้องส่ง)
            ok = pull(since, None if generic else cls)
            # 2) ไม่ได้ข้อมูล: ขอทั้งโครงการแล้วเลือกแถวของชนิดหน่วยนี้เอง
            if not ok and not generic:
                ok = pull(since, None)
        if back:
            until = (date.fromisoformat(old[0][0]) - timedelta(days=1)).isoformat()
            def pull_range(a, b):
                if not pull(a, None if generic else cls, b) and not generic:
                    pull(a, None, b)
            try:
                try:
                    pull_range(start_all, until)
                except Exception as e1:
                    # API บางครั้งตอบ 400 ตอนเปิดหน้าถัดไปของช่วงยาวหลายสิบปี: แบ่งขอทีละ 2 ปี
                    log(f"    {code}: ขอช่วงยาวไม่ได้ ({str(e1)[:60]}) แบ่งขอทีละ 2 ปี")
                    a = date.fromisoformat(start_all)
                    end = date.fromisoformat(until)
                    while a <= end:
                        b = min(end, date(a.year + 2, a.month, min(a.day, 28)) - timedelta(days=1))
                        pull_range(a.isoformat(), b.isoformat())
                        a = b + timedelta(days=1)
                with lock:
                    full_set.add(fid)   # ดึงย้อนหลังแล้ว (ได้หรือไม่ได้ก็ไม่ต้องลองซ้ำ)
                    nback[0] += 1
            except Exception as e:
                log(f"    ดึง NAV ย้อนหลังเพิ่มของ {code} ไม่สำเร็จ ({e}) จะลองใหม่รอบหน้า")
        if not ok and not old:
            with lock:
                if len(fails) < 25:
                    fails.append(f"{code} | proj {pid} | class '{cls}' | ชนิดหน่วยที่ API มี: {', '.join(sorted(seen_cls)[:6]) or '-'}")
                nfail[0] += 1
        merged = dict(old)
        if old:
            with lock:
                nfill[0] += sum(1 for d in rows if old[0][0] < d < old[-1][0] and d not in merged)
                nnew[0] += any(d > old[-1][0] for d in rows)
        merged.update(rows)
        # จุดล่าสุดที่รอบนี้ ก.ล.ต. ไม่ได้ส่งซ้ำในชื่อชนิดหน่วยนี้: จดไว้ตรวจว่าเป็นค่าของชนิดหน่วยอื่นที่เคยหยิบผิดหรือไม่
        unsure = [d for d, _v in old if d >= since and d not in rows] if old and n_cls[pid] > 1 else []
        if unsure:
            with lock:
                doubt[pid][fid] = (code, unsure, my_aum[0])
        data = sorted(([d, v] for d, v in merged.items() if d >= start_all), key=lambda x: x[0])
        tmp = f + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, f)
        return len(rows)

    t0, done = time.time(), 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(one, j) for j in jobs]
        for fu in as_completed(futs):
            fu.result()
            done += 1
            if done % 200 == 0 or done == len(jobs):
                eta = (time.time() - t0) / done * (len(jobs) - done)
                log(f"    NAV: {done:,}/{len(jobs):,} · เหลืออีกราว {eta / 60:.0f} นาที")

    def drop_mixed(pid):
        """เทียบจุดที่ยังไม่ยืนยันกับชนิดหน่วยอื่นในโครงการเดียวกัน ทั้งที่เก็บไว้และที่ ก.ล.ต. ส่งมาตอนนี้"""
        fids = {safe(pid) + "__" + safe(cl or "main") + ".json": {norm_cls(c), norm_cls(cl)} for c, p, cl in jobs if p == pid}
        kept = {}
        for x in fids:
            if os.path.exists(os.path.join(root, x)):
                with open(os.path.join(root, x), encoding="utf-8") as fh:
                    kept[x] = dict(json.load(fh))
        first = min(min(u) for _c, u, _a in doubt[pid].values())
        live = defaultdict(dict)
        try:
            for r in api.pages("/v2/fund/daily-info/nav", {"proj_id": pid, "end_nav_date": today.isoformat(),
                                                           "start_nav_date": (date.fromisoformat(first) - timedelta(days=14)).isoformat()}):
                v, d = num(r.get("last_val")), str(r.get("nav_date") or "")[:10]
                if v and d:
                    live[norm_cls(r.get("fund_class_name") or r.get("class_abbr_name") or "")].setdefault(d, v)
        except Exception:
            live.clear()   # ขอไม่ได้: เทียบกับที่เก็บไว้อย่างเดียว
        for x, (code, unsure, aum) in doubt[pid].items():
            mine = dict(kept[x])
            sibs = [s for y, s in kept.items() if y != x] + [s for k, s in live.items() if k not in fids[x]]
            gone = [d for d in sorted(unsure) if d in mine and not_mine(d, mine, sibs)]
            if not gone:
                continue
            tmp = os.path.join(root, x) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(sorted([d, v] for d, v in mine.items()), fh)
            os.replace(tmp, os.path.join(root, x))
            with lock:
                wrong.append(f"{code} {', '.join(gone)}")
                if (aums.get(x) or [""])[0] >= gone[0]:   # AUM ก็มาจากชนิดหน่วยอื่นด้วย
                    if aum:
                        aums[x] = list(aum)
                    else:
                        aums.pop(x)

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(drop_mixed, list(doubt)))
    with open(aum_file, "w", encoding="utf-8") as fh:
        json.dump(aums, fh)
    with open(full_file, "w", encoding="utf-8") as fh:
        json.dump(sorted(full_set), fh)
    left = sum(1 for _c, _p, _cl in jobs if (safe(_p) + "__" + safe(_cl or "main") + ".json") not in full_set)
    log(f"  NAV ย้อนหลังเพิ่ม (ก่อนข้อมูลเดิม): รอบนี้ {nback[0]:,} ชนิดหน่วย · ดึงครบแล้ว {len(full_set):,} · ยังเหลือราว {left:,} (ทำต่อรอบหน้า)")
    log(f"  NAV วันใหม่กว่าเดิม: {nnew[0]:,} ชนิดหน่วย · เติมวันที่เคยขาด: {nfill[0]:,} จุด")
    log(f"  เอา NAV ของชนิดหน่วยอื่นที่ปนมาออก: {len(wrong):,} ชนิดหน่วย" + (" · " + " | ".join(sorted(wrong)[:15]) if wrong else ""))
    if odd:
        log(f"  ใช้ NAV จากชื่อชนิดหน่วยที่ไม่ตรงกับทะเบียน: {len(set(odd)):,} ชนิดหน่วย · " + " | ".join(sorted(set(odd))[:15]))
    if nav_keys:
        log("  ช่องข้อมูลใน NAV รายวัน:", ", ".join(nav_keys[0]))
    log(f"  ✓ มูลค่าทรัพย์สินสุทธิ (AUM) {len(aums):,} ชนิดหน่วย")
    if nfail[0]:
        log(f"  ! ไม่พบ NAV จาก ก.ล.ต. {nfail[0]:,} ชนิดหน่วย ตัวอย่าง:")
        for x in fails:
            log("    -", x)


def fetch_master_isin(api, cache, profiles):
    """ISIN ของกองทุนหลัก: ดูจากพอร์ตรายไตรมาสล่าสุดของกอง feeder (หลักทรัพย์ต่างประเทศที่ถือมากที่สุด)"""
    got = cache.load("master_isin") or {}
    feeders = sorted({p["proj_id"] for p in profiles if p.get("feederfund_master_fund")} - set(got))
    if not feeders:
        return got
    log(f"• ดึง ISIN ของกองทุนหลัก ({len(feeders):,} กอง feeder)")
    since = (date.today() - timedelta(days=270)).strftime("%Y%m")
    lock = threading.Lock()

    def one(pid):
        try:
            rows = list(api.pages("/v2/fund/outstanding/portfolio", {"proj_id": pid, "start_period": since}))
        except ValueError:
            rows = list(api.pages("/v2/fund/outstanding/portfolio", {"proj_id": pid}))
        if not rows:
            return pid, None
        last = max(int(r.get("period") or 0) for r in rows)
        cand = [r for r in rows if int(r.get("period") or 0) == last and r.get("isin_code")
                and re.match(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$", str(r["isin_code"]).strip().upper())
                and not str(r["isin_code"]).upper().startswith("TH")]
        if not cand:
            return pid, None
        top = max(cand, key=lambda r: num(r.get("percent_nav")) or 0)
        return pid, {"isin": str(top["isin_code"]).strip(), "name": top.get("issuer") or top.get("issue_code") or "",
                     "pct": num(top.get("percent_nav")), "asof": top.get("as_of_date") or str(last)}

    done = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        for fu in as_completed([ex.submit(one, p) for p in feeders]):
            try:
                pid, v = fu.result()
            except Exception as e:
                log(f"  ข้ามบางกอง ({e})")
                continue
            with lock:
                got[pid] = v
                done += 1
                if done % 200 == 0:
                    cache.save("master_isin", got)
                    log(f"    ISIN กองทุนหลัก: {done:,}/{len(feeders):,}")
    cache.save("master_isin", got)
    log(f"  ได้ ISIN กองทุนหลัก {sum(1 for v in got.values() if v):,} กอง")
    return got


# ชื่อผู้ออกตราสารที่ไม่มี ISIN (เช่น เงินฝาก/บัตรเงินฝากธนาคารต่างประเทศ) → ประเทศ
ISSUER_CTRY = [
    (r"qatar|\bqnb\b|doha bank|\bqiib\b|masraf al rayan|dukhan", "QA"),
    (r"abu dhabi|emirates|\bdubai\b|mashreq|\badcb\b|sharjah|\buae\b", "AE"),
    (r"kuwait|burgan|warba", "KW"), (r"saudi|al ?rajhi|riyad bank|alinma|arab national bank|\bsnb\b", "SA"),
    (r"bahrain|ahli united|gulf international", "BH"), (r"muscat|oman", "OM"),
    (r"hong kong|bank of east asia|hang seng", "HK"),
    (r"agricultural bank of china|bank of china|china construction|industrial and commercial bank|\bicbc\b|bank of communications|china merchants|china citic|pudong|ping an|everbright|minsheng|postal savings|industrial bank co|china development|export-import bank of china|\bchina\b|\bprc\b", "CN"),
    (r"taiwan|cathay united|chinatrust|ctbc|mega international|e\.sun", "TW"),
    (r"mizuho|mufg|mitsubishi|sumitomo|\bsmbc\b|norinchukin|resona|nomura|\bjapan", "JP"),
    (r"\bkorea|\bkdb\b|kookmin|shinhan|woori|hana bank|nonghyup|kexim", "KR"),
    (r"\bdbs\b|oversea-chinese|\bocbc\b|united overseas|\buob\b|singapore", "SG"),
    (r"maybank|malayan banking|\bcimb\b|\brhb\b|public bank|malaysia|berhad|\bbhd\b|ambank|cagamas|hong leong|danamodal|khazanah", "MY"),
    (r"indonesia|bank rakyat|mandiri|negara indonesia", "ID"), (r"vietinbank|vietcombank|\bbidv\b|vietnam", "VN"),
    (r"philippine|\bbdo\b|metropolitan bank", "PH"), (r"india|icici|hdfc|axis bank|bank of baroda|\bsbi\b", "IN"),
    (r"treasury|united states|bank of america|jpmorgan|citibank|citigroup|wells fargo|goldman sachs|morgan stanley", "US"),
    (r"barclays|lloyds|natwest|united kingdom|standard chartered", "GB"),
    (r"bnp paribas|credit agricole|cr[eé]dit agricole|societe generale|soci[eé]t[eé] g[eé]n[eé]rale|natixis|france", "FR"),
    (r"deutsche|commerzbank|germany|kfw", "DE"), (r"\bing bank|abn amro|rabobank|netherlands", "NL"),
    (r"\bubs\b|credit suisse|switzerland", "CH"), (r"santander|bbva|spain", "ES"), (r"intesa|unicredit|italy", "IT"),
    (r"australia|\banz\b|commonwealth bank|westpac|macquarie", "AU"), (r"canada|royal bank of canada|toronto-dominion|scotia", "CA"),
]
ISSUER_CTRY = [(re.compile(p, re.I), c) for p, c in ISSUER_CTRY]


def issuer_country(txt):
    if re.search(r"[\u0E00-\u0E7F]", txt):
        return "TH"
    for rx, c in ISSUER_CTRY:
        if rx.search(txt):
            return c
    return None


def fetch_country_alloc(api, cache, profiles):
    """สัดส่วนการลงทุนรายประเทศ จากพอร์ตรายเดือนล่าสุด (/v2/fund/outstanding/portfolio)
    ใช้ช่องประเทศถ้า ก.ล.ต. มีให้ ไม่อย่างนั้นใช้ 2 ตัวแรกของ ISIN (ประเทศของผู้ออกหลักทรัพย์)
    เก็บไว้ใช้ซ้ำทั้งเดือน ดึงใหม่เมื่อขึ้นเดือนใหม่"""
    path = cache.path("country_alloc")
    got = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    month = date.today().strftime("%Y%m")
    projs = sorted({p["proj_id"] for p in profiles if p.get("fund_status") != "IPO"})
    todo = [p for p in projs if (got.get(p) or {}).get("m") != month or (got.get(p) or {}).get("v") != 5]
    if not todo:
        return got
    log(f"• ดึงสัดส่วนการลงทุนรายประเทศ ({len(todo):,} กอง)")
    since = (date.today() - timedelta(days=150)).strftime("%Y%m")
    lock = threading.Lock()
    shown = [False]
    isin_re = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")

    def one(pid):
        try:
            rows = list(api.pages("/v2/fund/outstanding/portfolio", {"proj_id": pid, "start_period": since}))
        except ValueError:
            rows = list(api.pages("/v2/fund/outstanding/portfolio", {"proj_id": pid}))
        if not rows:
            return pid, {"m": month, "rows": None}
        if not shown[0]:
            shown[0] = True
            log("  ช่องข้อมูลในพอร์ต:", ", ".join(sorted(rows[0].keys())))
        last = max(int(r.get("period") or 0) for r in rows)
        cur = [r for r in rows if int(r.get("period") or 0) == last]
        ckey = next((k for k in cur[0].keys() if "country" in k.lower() and any(str(r.get(k) or "").strip() for r in cur)), None)
        agg, src = defaultdict(float), "field" if ckey else "isin"
        if pid == "M0377_2556":   # K-SF: แสดงตัวอย่างโครงสร้างพอร์ตไว้ตรวจสอบ
            for r in cur[:60]:
                log("    [K-SF]", r.get("assetliab_id"), "|", r.get("assetliab_desc"), "|", r.get("issuer"), "|", r.get("isin_code"), "|", r.get("issue_code"), "|", r.get("percent_nav"))
        for r in cur:
            pct = num(r.get("percent_nav"))
            if not pct or pct <= 0:
                continue
            issuer = str(r.get("issuer") or "").strip()
            isin = str(r.get("isin_code") or "").strip().upper()
            # แถวสรุปยอดรวมของหมวด (ไม่มีทั้งผู้ออกและ ISIN) ไม่นับ ไม่อย่างนั้นรวมแล้วเกิน 100%
            if not issuer and not isin_re.match(isin) and not str(r.get("issue_code") or "").strip():
                continue
            # แถวยอดรวมทั้งกอง (มูลค่าทรัพย์สินสุทธิ 100%) และสัญญาอนุพันธ์ ไม่ใช่การลงทุนในประเทศใด
            if re.search(r"มูลค่าทรัพย์สินสุทธิ|ฟอร์เวิร์ด|ฟิวเจอร์ส|สวอป|ออปชั่น|forward|swap", str(r.get("assetliab_desc") or ""), re.I):
                continue
            if ckey:
                c = str(r.get(ckey) or "").strip().upper() or "?"
            elif isin_re.match(isin) and not isin.startswith(("XS", "TH")):
                c = isin[:2]
            else:
                # ดูชื่อผู้ออกก่อน (ชื่อไทย = ผู้ออกไทย) อย่าใช้ชื่อหมวดภาษาไทย เช่น "หุ้นกู้" มาตัดสิน ไม่อย่างนั้นทุกแถวกลายเป็นไทย
                c = issuer_country(issuer) if issuer else None
                if not c and re.search(r"\bpcl\b|public company limited|\(thailand\)|\(thai\)", issuer, re.I):
                    c = "TH"   # ชื่อบริษัทมหาชนแบบไทย
                if not c:
                    c = issuer_country(str(r.get("issue_code") or "")) if not re.search(r"[\u0E00-\u0E7F]", str(r.get("issue_code") or "")) else None
                code = str(r.get("issue_code") or "").strip().upper()
                if not c and not isin_re.match(isin) and isin_re.match(code) and not code.startswith("XS"):
                    c = code[:2]   # บางแถวใส่ ISIN ไว้ในช่องรหัสตราสาร เช่น MYBRD2600415
                c = c or (isin[:2] if isin_re.match(isin) else None)
                if not c and not isin_re.match(code):
                    # ตราสารในประเทศที่ไม่มี ISIN: พันธบัตรรัฐบาล/ธปท. ตั๋วเงินคลัง เงินฝาก ใช้รหัสแบบไทย (CB, LB, TB…)
                    desc = str(r.get("assetliab_desc") or "")
                    if re.search(r"พันธบัตร|ตั๋วเงินคลัง|ตั๋วแลกเงิน|ตั๋วสัญญาใช้เงิน|เงินฝาก|ธนาคารแห่งประเทศไทย|กระทรวงการคลัง|รัฐวิสาหกิจ", desc) or re.match(r"^(CBF?|LB|TB|BOT|SB)\d", code):
                        c = "TH"
                c = c or "?"
                if c == "?" and pid == "M0377_2556":
                    log("    [K-SF ?]", r.get("assetliab_desc"), "|", issuer, "|", isin, "|", code, "|", pct)
            agg[c] += pct
        if pid == "M0377_2556":
            log("    [K-SF] รวม %:", round(sum(agg.values()), 2), dict(agg))
        tot = sum(agg.values())
        if tot > 105:   # มีแถวยอดรวมของหมวดปนกับรายตัว (นับซ้ำ): ปรับสัดส่วนให้รวมเป็น 100%
            agg = {c: v * 100 / tot for c, v in agg.items()}
        out = sorted(([c, round(v, 2)] for c, v in agg.items()), key=lambda x: -x[1])
        asof = cur[0].get("as_of_date") or str(last)
        return pid, {"m": month, "v": 5, "asof": asof, "src": src, "rows": out[:16] or None}

    done = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        for fu in as_completed([ex.submit(one, p) for p in todo]):
            try:
                pid, v = fu.result()
            except Exception as e:
                log(f"  ข้ามบางกอง ({e})")
                continue
            with lock:
                got[pid] = v
                done += 1
                if done % 300 == 0:
                    cache.save("country_alloc", got)
                    log(f"    สัดส่วนรายประเทศ: {done:,}/{len(todo):,}")
    cache.save("country_alloc", got)
    log(f"  ได้สัดส่วนรายประเทศ {sum(1 for v in got.values() if v and v.get('rows')):,} กอง")
    return got


def fetch_dividends(api, cache, projs):
    rows = cache.load("dividend_history")
    if rows is None:
        log("• ดึงประวัติการจ่ายปันผล")
        start = (date.today() - timedelta(days=3660)).isoformat()
        try:   # API ไม่รับตัวกรองวันที่ ดึงทั้งหมดแล้วกรองเอง
            rows = [r for r in api.pages("/v2/fund/daily-info/dividend-history", {}, label="dividends")
                    if r.get("proj_id") in projs and str(r.get("dividend_date") or r.get("book_close_date") or "")[:10] >= start]
        except Exception as e:
            log(f"  ดึงประวัติปันผลไม่สำเร็จ ({e}) ใช้ชุดเดิมไปก่อน")
            try:
                with open(cache.path("dividend_history"), encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return []
        cache.save("dividend_history", rows)
    return rows


def thin(series, daily_days=400):
    """เก็บรายวันช่วง ~13 เดือนล่าสุด ก่อนหน้านั้นเก็บสัปดาห์ละจุด เพื่อให้ไฟล์เล็ก
    และเก็บวันสุดท้ายของทุกปีเสมอ เพราะสัปดาห์ที่คร่อมปีใหม่ (เช่น 30 ธ.ค. 2024 กับ 3 ม.ค. 2025)
    จะทำให้ NAV สิ้นปีหาย และผลตอบแทนรายปีในหน้าจำลองลงทุนผิด"""
    if not series:
        return series
    cut = (date.fromisoformat(series[-1][0]) - timedelta(days=daily_days)).isoformat()
    out, last_week = [], None
    old = [x for x in series if x[0] < cut]
    for i, (d, v) in enumerate(old):
        wk = date.fromisoformat(d).isocalendar()[:2]
        nxt = date.fromisoformat(old[i + 1][0]).isocalendar()[:2] if i + 1 < len(old) else None
        if wk != nxt or d[:4] != old[i + 1][0][:4]:
            out.append([d, v])
    return out + [x for x in series if x[0] >= cut]


NAV_JUMP = math.log(1.08)       # ขยับต่างจากกองเทียบเกิน 8% ในจุดเดียว = น่าสงสัย
NAV_BACK = math.log(1.15)       # หลังช่วงเพี้ยนต้องกลับมาใกล้ระดับเดิม (ไม่เกิน 15%)
NAV_BAD_DAYS = 75               # ช่วงเพี้ยนยาวสุดที่จะตัด
NAV_BAD_DAYS_OTHER = 5          # เทียบกับคนละกอง (ไม่ใช่ชนิดหน่วยพี่น้อง): ตัดได้เฉพาะช่วงสั้นๆ
NAV_CHECK_DAYS = 800            # ตรวจย้อนหลังกี่วัน


def usd_start(code, series):
    """ชนิดหน่วย USD: คืนวันที่ NAV เริ่มเป็นดอลลาร์จริง (NAV ลดเหลือราว 1/20-1/50 ในจุดเดียว) ไม่มี = None
    ข้อมูลก่อนหน้านั้นเป็น NAV บาทของชนิดหน่วยอื่นที่ได้มาตอนขอทั้งโครงการ หรือราคาตั้งต้นก่อนเปิดกอง"""
    if "USD" not in code.upper():
        return None
    hit = None
    for (_, a), (d, b) in zip(series, series[1:]):
        if b > 0 and 20 <= a / b <= 50:
            hit = d
    return hit


def par_start(series, sibs):
    """ชนิดหน่วยที่ช่วงแรกเป็นราคาตั้งต้น 10 ก่อนเปิดขายจริง แล้ว NAV จุดถัดไปเท่ากับชนิดหน่วยพี่น้อง: คืนวันที่ NAV จริงเริ่ม
    ตัดเฉพาะเมื่อวันนั้นพี่น้องไม่ได้อยู่ใกล้ 10 (กองที่เริ่มพร้อมกันที่ 10 จริงจึงไม่โดนตัด)"""
    i = 0
    while i < len(series) and series[i][1] == 10:
        i += 1
    if not 0 < i < len(series):
        return None
    (d0, _), (d1, v) = series[i - 1], series[i]
    ok = v > 0 and any(p.get(d0, 0) > 0 and p.get(d1, 0) > 0 and abs(math.log(p[d0] / 10)) > NAV_JUMP and abs(p[d1] / v - 1) < 0.005 for p in sibs)
    return d1 if ok else None


def bad_nav_dates(series, peers, max_days=NAV_BAD_DAYS):
    """วันที่ NAV กระโดดออกจากกองเทียบ (ชนิดหน่วยพี่น้อง หรือกองที่ลงทุนกองหลักเดียวกัน) แล้วเด้งกลับ
    series = [(วันที่, NAV)], peers = [{วันที่: NAV}] · ตัดเฉพาะเมื่อกองเทียบไม่ได้ขยับตาม ตลาดผันผวนจริงจึงไม่โดนตัด"""
    own, exc = [0.0], [0.0]
    for (d0, a), (d1, b) in zip(series, series[1:]):
        m = math.log(b / a) if a > 0 and b > 0 else 0.0
        ref = [math.log(p[d1] / p[d0]) for p in peers if p.get(d0, 0) > 0 and p.get(d1, 0) > 0]
        own.append(m)
        exc.append(m - statistics.median(ref) if ref else 0.0)

    def jump(i):
        return abs(exc[i]) > NAV_JUMP and abs(own[i]) > NAV_JUMP and own[i] * exc[i] > 0

    bad, i = set(), 1
    while i < len(series):
        end = None
        if jump(i):
            lvl, first = exc[i], date.fromisoformat(series[i][0])
            for k in range(i + 1, len(series)):
                if (date.fromisoformat(series[k][0]) - first).days > max_days:
                    break
                lvl += exc[k]
                if jump(k) and abs(lvl) < NAV_BACK and exc[k] * (lvl - exc[k]) < 0:
                    end = k
                    break
        if end:
            bad.update(d for d, _ in series[i:end])
            i = end + 1
        else:
            i += 1
    return bad


def nav_filters(series_of, group_of, master_of):
    """หาจุด NAV ที่จะไม่แสดงบนเว็บ (ไฟล์ NAV ดิบใน cache ไม่ถูกแก้) คืน {code: (วันเริ่มใช้ได้หรือ None, {วันที่ตัด})}"""
    by_grp, by_mst, out = defaultdict(list), defaultdict(list), {}
    maps = {c: dict(s) for c, s in series_of.items()}
    for c in series_of:
        by_grp[group_of[c]].append(c)
        if master_of.get(c):
            by_mst[master_of[c]].append(c)
    for c, s in series_of.items():
        start = usd_start(c, s) or par_start(s, [maps[x] for x in by_grp[group_of[c]] if x != c])
        if start:
            s = [x for x in s if x[0] >= start]
        big = any(a > 0 and b > 0 and abs(math.log(b / a)) > NAV_JUMP for (_, a), (_, b) in zip(s, s[1:]))
        bad = set()
        if big:
            peers, days = [maps[x] for x in by_grp[group_of[c]] if x != c], NAV_BAD_DAYS
            if not peers:
                peers = [maps[x] for x in by_mst.get(master_of.get(c), []) if x != c]
                days = NAV_BAD_DAYS_OTHER
                peers = peers if len(peers) >= 2 else []   # คนละกอง: ต้องมีอย่างน้อย 2 กองยืนยัน
            if peers:
                bad = bad_nav_dates(s, peers, days)
        if start or bad:
            out[c] = (start, bad)
    return out


def write_history(cache, divs):
    """ไฟล์ history/bXX.js: NAV (ย่อแล้ว) + ประวัติปันผล ต่อชนิดหน่วย"""
    out, index, targets = BUILT["out"], BUILT["index"], BUILT["targets"]
    root = os.path.join(cache.root, "nav")
    by_proj = defaultdict(list)
    for r in divs:
        by_proj[r["proj_id"]].append(r)
    hist = defaultdict(dict)
    proj_match = {}
    codes_by_pid = defaultdict(set)
    for c_, p_, _, _ in targets:
        codes_by_pid[p_].add(c_.upper())
    for r in divs:
        if str(r.get("class_abbr_name") or "").strip().upper() in codes_by_pid.get(r["proj_id"], set()):
            proj_match[r["proj_id"]] = True
    n_cls = defaultdict(int)
    for _, pid_, _, _ in targets:
        n_cls[pid_] += 1
    pos = {row[0]: i for i, row in enumerate(index)}
    nav_col = BUILT["meta"]["cols"].index("nav")
    try:
        with open(os.path.join(root, "_aum.json"), encoding="utf-8") as fh:
            aums = json.load(fh)
    except Exception:
        aums = {}
    # ตัวกรอง NAV ผิดปกติ: อ่านช่วงล่าสุดของทุกชนิดหน่วยก่อน เพื่อเทียบกันเอง
    recent, since = {}, (date.today() - timedelta(days=NAV_CHECK_DAYS)).isoformat()
    for code, pid, cls, vis in targets:
        f = os.path.join(root, safe(pid) + "__" + safe(cls or "main") + ".json")
        if vis and os.path.exists(f):
            with open(f, encoding="utf-8") as fh:
                recent[code] = [(sys.intern(d), v) for d, v in json.load(fh) if d >= since]
    mkey_col, type_col = BUILT["meta"]["cols"].index("mkey"), BUILT["meta"]["cols"].index("type")
    # กองน้ำมันถือกองหลักต่างกันแต่ราคาไปทางเดียวกัน จึงเทียบกันเองได้
    master_of = {c: "OIL" if index[i][type_col] == "cmdty" and "OIL" in c.upper() else index[i][mkey_col] for c, i in pos.items()}
    drop = nav_filters(recent, {c: p for c, p, _, _ in targets}, master_of)
    for c, (start, bad) in sorted(drop.items()):
        log(f"  ตัด NAV ผิดปกติ {c}:" + (f" ข้อมูลก่อน {start}" if start else "") + (f" {len(bad)} จุด {min(bad)} ถึง {max(bad)}" if bad else ""))
    for code, pid, cls, vis in targets:
        rec = {}
        f = os.path.join(root, safe(pid) + "__" + safe(cls or "main") + ".json")
        if vis and os.path.exists(f):
            with open(f, encoding="utf-8") as fh:
                ser = json.load(fh)
            if code in drop:
                start, bad = drop[code]
                ser = [x for x in ser if x[0] not in bad and (not start or x[0] >= start)]
            ser = thin(ser)
            if len(ser) >= 2:
                d0 = date.fromisoformat(ser[0][0]).toordinal()
                prev, deltas = d0, []
                for d, _ in ser:
                    o = date.fromisoformat(d).toordinal()
                    deltas.append(o - prev)
                    prev = o
                rec["n"] = [date.fromisoformat(ser[0][0]).isoformat(), deltas, [round(v, 4) for _, v in ser]]
                index[pos[code]][nav_col] = 1
            a = aums.get(os.path.basename(f))
            if a and a[1]:
                rec["a"] = [a[0], round(a[1])]
        dv = by_proj.get(pid, [])
        if dv:
            mine = [r for r in dv if str(r.get("class_abbr_name") or "").strip().upper() in (code.upper(), (cls or "").upper())]
            if not mine and n_cls.get(pid, 0) <= 1:   # กองชนิดหน่วยเดียว ชื่อในข้อมูลปันผลอาจไม่ตรงรหัส
                mine = dv
            elif not mine and not proj_match.get(pid) and re.search(r"(-|\(|^)L?D\)?$|DIV|-D[A-Z]*$", code.upper()):
                mine = dv   # ชื่อชนิดหน่วยในข้อมูลปันผลเป็นชื่อเก่า: ให้ชนิดหน่วยแบบจ่ายปันผล
            pts = sorted({(str(r.get("dividend_date") or r.get("book_close_date") or "")[:10], num(r.get("dividend_value"))) for r in mine
                          if num(r.get("dividend_value"))}, reverse=True)
            if pts:
                rec["dv"] = [[d, v] for d, v in pts if d]
        if rec:
            hist[bucket(pid)][code] = rec
    hdir = os.path.join(out, "history")
    os.makedirs(hdir, exist_ok=True)
    for f in os.listdir(hdir):
        if f.endswith(".js"):
            os.remove(os.path.join(hdir, f))
    for b, d in hist.items():
        write_js(os.path.join(hdir, b + ".js"), f"window.FUND_HISTORY && window.FUND_HISTORY({json.dumps(b)}, ", d, ");")
    write_js(os.path.join(out, "fund_index.js"), "window.FUND_INDEX = ", {"meta": BUILT["meta"], "rows": index})
    size = sum(os.path.getsize(os.path.join(hdir, f)) for f in os.listdir(hdir))
    log(f"✓ NAV {sum(1 for r in index if r[nav_col]):,} ชนิดหน่วย · ปันผล {sum(1 for b in hist.values() for r in b.values() if 'dv' in r):,} ชนิดหน่วย ({size / 1e6:.1f} MB)")


def short_amc(a):
    en = (a.get("comp_name_en") or "").upper()
    th = a.get("comp_name_th") or ""
    # ใช้ชื่อสั้นที่คนคุ้น ถ้าเดาไม่ได้ให้ใช้ชื่อไทยโดยตัดคำนำหน้า
    known = [("KASIKORN", "KAsset"), ("SCB", "SCBAM"), ("KRUNG THAI", "KTAM"), ("KRUNGSRI", "Krungsri"), ("AYUDHYA", "Krungsri"),
             ("BBL", "BBLAM"), ("BANGKOK BANK", "BBLAM"), ("TMB", "ttb"), ("EASTSPRING", "Eastspring"), ("UOB", "UOBAM"),
             ("PRINCIPAL", "Principal"), ("MFC", "MFC"), ("KIATNAKIN", "KKPAM"), ("KKP", "KKPAM"), ("TISCO", "TISCO"),
             ("ASSET PLUS", "Asset Plus"), ("LAND AND HOUSES", "LHFund"), ("LH FUND", "LHFund"), ("ONE ASSET", "ONEAM"),
             ("DAOL", "DAOL"), ("TALIS", "Talis"), ("KRUNGTHAI", "KTAM"), ("MERCHANT PARTNERS", "MPAM"), ("YUANTA", "Yuanta"),
             ("XSPRING", "Xspring"), ("INNOTECH", "InnoTech"), ("KIATNAKIN PHATRA", "KKPAM"), ("WEALTH", "Wealth"),
             ("ABERDEEN", "abrdn"), ("ABRDN", "abrdn"), ("ROJANA", "Rojana"), ("BCAP", "BCAP"), ("TRUE", "True"),
             ("GULF", "Gulf"), ("SIAM", "Siam"), ("PHILLIP", "Phillip"), ("BLUEBELL", "Bluebell"), ("WE ", "WE"), ("FINNOMENA", "Finnomena"), ("AIA", "AIA"), ("SAWAKAMI", "Sawakami"), ("FIRST PLUS", "First Plus"),
             ("ABERDEEN", "abrdn"), ("LAND & HOUSES", "LHFund"), ("XSPRING", "Xspring"), ("PHILLIP", "Phillip")]
    for k, v in known:
        if k in en:
            return v
    return re.sub(r"^บริษัท(หลักทรัพย์จัดการกองทุน|หลักทรัพย์)?\s*|\s*จำกัด.*$", "", th).strip() or a.get("unique_id")


def safe(s):
    return re.sub(r"[^A-Za-z0-9_-]", "_", s)


def write_js(path, head, data, tail=";"):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(head)
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.write(tail + "\n")
    os.replace(tmp, path)


# ---------------------------------------------------------------- main
def read_key(args):
    if args.key_file:
        return open(args.key_file, encoding="utf-8").read().strip()
    if os.environ.get("SEC_API_KEY"):
        return os.environ["SEC_API_KEY"].strip()
    # ไฟล์ .env ข้างสคริปต์ (หรือโฟลเดอร์แม่) เช่น SEC_API_KEY=xxxx
    for d in (HERE, os.path.dirname(HERE)):
        envf = os.path.join(d, ".env")
        if os.path.exists(envf):
            with open(envf, encoding="utf-8-sig") as fh:
                for line in fh:
                    m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
                    if m and "KEY" in m.group(1).upper() and ("SEC" in m.group(1).upper() or m.group(1).upper() in ("API_KEY", "SUBSCRIPTION_KEY")):
                        v = m.group(2).strip().strip('"').strip("'")
                        if v:
                            log(f"ใช้ key จาก {envf} ({m.group(1)})")
                            return v
    f = os.path.join(HERE, "sec_api_key.txt")
    if os.path.exists(f):
        return open(f, encoding="utf-8").read().strip()
    k = getpass.getpass("วาง SEC API key (ตัวอักษรจะไม่แสดง) แล้วกด Enter: ").strip()
    if k and input("บันทึก key ไว้ใน sec_api_key.txt สำหรับครั้งต่อไปไหม? [y/N] ").strip().lower() == "y":
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(k)
    return k


def main():
    ap = argparse.ArgumentParser(description="ดึง factsheet กองทุนรวมทุกกองในไทยจาก SEC Open API")
    ap.add_argument("--key-file")
    ap.add_argument("--out", default=os.path.join(HERE, "data"))
    ap.add_argument("--cache", default=os.path.join(HERE, "cache"))
    ap.add_argument("--refresh", action="store_true", help="ไม่ใช้ข้อมูลที่ดึงไว้แล้ว ดึงใหม่ทั้งหมด")
    ap.add_argument("--nav-years", type=float, default=30, help="ดึง NAV ย้อนหลังกี่ปี (0 = ไม่ดึง)")
    ap.add_argument("--nav-check", action="store_true", help="ทดสอบว่า ก.ล.ต. ส่ง NAV ล่าสุดถึงวันไหน")
    ap.add_argument("--check", action="store_true", help="ทดสอบเรียก API 1 ครั้งแล้วแสดงผลละเอียด")
    ap.add_argument("--build-only", action="store_true", help="สร้างไฟล์จาก cache เท่านั้น ไม่เรียก API")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cache = Cache(args.cache, args.refresh)
    BUILT["cache_root"] = args.cache
    if args.build_only:
        api = None
    else:
        key = read_key(args)
        if not key:
            sys.exit("ไม่มี API key")
        api = Api(key)
    if args.nav_check:
        api = Api(key)
        for params in [{"proj_id": "M0159_2555", "fund_class_name": "K-USA-A(A)", "start_nav_date": "2026-11-25", "end_nav_date": date.today().isoformat()},
                       {"proj_id": "M0159_2555", "start_nav_date": "2026-11-25", "end_nav_date": date.today().isoformat()}]:
            d = api.get("/v2/fund/daily-info/nav", dict(params, page_size=100))
            ds = sorted(str(i.get("nav_date"))[:10] for i in (d.get("items") or []))
            log(params, "ได้", len(ds), "แถว", ds[:1], "ถึง", ds[-1:])
        return
    if args.check:
        import ssl
        log(f"Python {sys.version.split()[0]} · {ssl.OPENSSL_VERSION}")
        log("proxy:", urllib.request.getproxies() or "ไม่มี")
        log("ตรวจใบรับรองด้วย:", SSL_MODE)
        req = urllib.request.Request(BASE + "/v2/fund/general-info/amcs?page_size=5",
                                     headers={"Ocp-Apim-Subscription-Key": key, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30, context=SSL_CTX) as r:
                log("สำเร็จ HTTP", r.status, r.read()[:300].decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            log("HTTP", e.code, e.read()[:500].decode("utf-8", "replace"))
        except Exception as e:
            log("ผิดพลาด:", type(e).__name__, getattr(e, "reason", e))
        return
    t0 = time.time()
    amcs, profiles, specs, fact = fetch_all(api, cache)
    if api:
        try:
            fetch_master_isin(api, cache, profiles)
        except Exception as e:
            log(f"  ดึง ISIN กองทุนหลักไม่สำเร็จ ({e}) ข้ามไปก่อน")
        try:
            fetch_country_alloc(api, cache, profiles)
        except Exception as e:
            log(f"  ดึงสัดส่วนรายประเทศไม่สำเร็จ ({e}) ข้ามไปก่อน")
    build(amcs, profiles, specs, fact, args.out)
    if args.nav_years > 0:
        if api:
            fetch_nav(api, cache, BUILT["targets"], args.nav_years)
        divs = cache.load("dividend_history")
        if divs is None and api:
            divs = fetch_dividends(api, cache, {p["proj_id"] for p in profiles})
        write_history(cache, divs or [])
    if api:
        log(f"  เรียก API {api.calls:,} ครั้ง ใช้เวลา {(time.time() - t0) / 60:.1f} นาที")


if __name__ == "__main__":
    main()
