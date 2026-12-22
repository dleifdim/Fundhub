# สร้างข้อมูล "พอร์ตของกองทุนหลัก" ของกอง feeder -> site/master/master.json
# แหล่งข้อมูล
#   1) factsheet (PDF) ของกองไทยที่ ก.ล.ต. เก็บไว้: ทรัพย์สิน 5 อันดับแรกและการจัดสรรรายประเทศของกองทุนหลัก (ถ้า บลจ. เปิดเผย)
#   2) ไฟล์รายการหลักทรัพย์ที่ผู้ออก ETF เปิดให้ดาวน์โหลด: Invesco (JSON), State Street SPDR (xlsx)
#   3) ทรัสต์ที่ถือสินทรัพย์เดียว (ทองคำ น้ำมัน บิตคอยน์): ระบุตรง ๆ
# รันบนเครื่องของ GitHub (ไม่ต้องใช้คีย์ ก.ล.ต.) สัปดาห์ละครั้ง
import io, json, os, re, sys, time, tempfile, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed
from datetime import datetime, timezone

import master_factsheet as mf

UA = "FundHub/1.0 (Thai mutual fund info site; https://dleifdim.github.io/Fundhub/; dleifdim@users.noreply.github.com)"
INDEX_URL = "https://dleifdim.github.io/Fundhub/data/fund_index.js"
OUT = "site/master/master.json"


def log(*a):
    print(*a, flush=True)


def get(url, data=None, headers=None, tries=3, timeout=60):
    h = {"User-Agent": UA, "Accept": "*/*"}; h.update(headers or {})
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404, 410): break   # ไม่มีไฟล์หรือไม่อนุญาต: ไม่ลองซ้ำ
            time.sleep(4 * (i + 1))
        except Exception as e:
            last = e; time.sleep(4 * (i + 1))
    raise RuntimeError(f"{getattr(last, 'code', '')} {last}")


def load_feeders():
    s = get(INDEX_URL).decode("utf-8")
    d = json.loads(s[s.index("{"): s.rstrip().rstrip(";").rindex("}") + 1])
    feeders = {}
    for r in d["rows"]:
        code, proj, url, mname, misin = r[0], r[1], r[13], r[18], r[24]
        if not mname: continue
        f = feeders.setdefault(proj, {"codes": [], "url": url, "master": r[19] or mname, "isin": misin or ""})
        f["codes"].append(code)
        if not f["url"] and url: f["url"] = url
        if not f["isin"] and misin: f["isin"] = misin
    return feeders


# ---------------- 1) factsheet ----------------
def one_factsheet(proj, f, tmp):
    url = f["url"]
    if not url or not url.lower().endswith(".pdf"):
        return proj, None
    path = os.path.join(tmp, proj + ".pdf")
    try:
        open(path, "wb").write(get(url, timeout=90))
        r = mf.find_master(path, f["isin"])
    except Exception as e:
        return proj, {"err": str(e)[:120]}
    finally:
        try: os.remove(path)
        except OSError: pass
    out = {}
    if r.get("top"): out["top"] = [[n[:80], round(p, 2)] for n, p in r["top"][:10]]
    if r.get("ctry"):
        agg = {}
        for c, p in r["ctry"]: agg[c] = round(agg.get(c, 0) + p, 2)
        out["ctry"] = sorted(([c, p] for c, p in agg.items()), key=lambda x: -x[1])
    if out:
        out["asof"] = r.get("asof"); out["src"] = "factsheet"; out["url"] = url
    return proj, out or None


def run_factsheets(feeders):
    res = {}
    tmp = tempfile.mkdtemp()
    items = list(feeders.items())
    done = 0
    # อ่าน PDF ใช้ CPU มาก: แยกเป็นหลายโปรเซส (เครื่อง GitHub มี 4 คอร์)
    with ProcessPoolExecutor(max_workers=max(2, (os.cpu_count() or 2))) as ex:
        futs = [ex.submit(one_factsheet, p, f, tmp) for p, f in items]
        for fu in as_completed(futs):
            p, v = fu.result()
            done += 1
            if v and not v.get("err"): res[p] = v
            if done % 100 == 0: log(f"  factsheet {done}/{len(items)} · ได้ข้อมูล {len(res)}")
    return res


# ---------------- 2) ETF จากผู้ออก ----------------
def isin_to_ticker(isins):
    out = {}
    isins = list(isins)
    for i in range(0, len(isins), 10):
        chunk = isins[i:i + 10]
        body = json.dumps([{"idType": "ID_ISIN", "idValue": x} for x in chunk]).encode()
        try:
            res = json.loads(get("https://api.openfigi.com/v3/mapping", body, {"Content-Type": "application/json"}))
        except Exception as e:
            log("  OpenFIGI:", e); res = [{}] * len(chunk)
        for x, r in zip(chunk, res):
            d = (r or {}).get("data") or []
            us = [z for z in d if z.get("exchCode") in ("US", "UN", "UP", "UQ", "UA", "UR", "UV", "UW")]
            if us or d: out[x] = (us or d)[0].get("ticker")
        time.sleep(2.7)  # OpenFIGI ไม่ใช้คีย์: 25 ครั้งต่อนาที
    return out


def invesco(ticker):
    j = json.loads(get(f"https://dng-api.invesco.com/cache/v1/accounts/en_US/shareclasses/{ticker}/holdings/fund?idType=ticker&productType=ETF"))
    hs = j.get("holdings") or []
    if not hs: return None
    agg = {}
    for h in hs:
        n = (h.get("issuerName") or h.get("ticker") or "").strip()
        if not n: continue
        agg[n] = agg.get(n, 0) + float(h.get("percentageOfTotalNetAssets") or 0)
    top = sorted(agg.items(), key=lambda kv: -kv[1])[:10]
    return {"top": [[n, round(p, 2)] for n, p in top], "asof": j.get("effectiveBusinessDate") or j.get("effectiveDate"),
            "n": j.get("totalNumberOfHoldings") or len(hs), "src": "Invesco",
            "url": f"https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker={ticker}"}


def ssga(ticker):
    import openpyxl
    b = get(f"https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-{ticker.lower()}.xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(b), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    asof = None
    for r in rows[:6]:
        for c in r:
            if isinstance(c, str) and re.search(r"As of", c, re.I):
                m = re.search(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", c)
                if m: asof = datetime.strptime(m.group(0), "%d-%b-%Y").strftime("%Y-%m-%d")
    hdr_i = next((i for i, r in enumerate(rows) if r and any(str(c).strip().lower() == "weight" for c in r if c)), None)
    if hdr_i is None: return None
    hdr = [str(c or "").strip().lower() for c in rows[hdr_i]]
    ni, wi = hdr.index("name"), hdr.index("weight")
    agg = {}
    for r in rows[hdr_i + 1:]:
        if not r or r[ni] is None or r[wi] in (None, ""): continue
        try: w = float(r[wi])
        except (TypeError, ValueError): continue
        n = str(r[ni]).strip()
        agg[n] = agg.get(n, 0) + w
    if not agg: return None
    top = sorted(agg.items(), key=lambda kv: -kv[1])[:10]
    return {"top": [[n, round(p, 2)] for n, p in top], "asof": asof, "n": len(agg), "src": "State Street (SPDR)",
            "url": f"https://www.ssga.com/us/en/intermediary/etfs/{ticker.lower()}"}


SINGLE = {  # ทรัสต์ที่ถือสินทรัพย์เดียว
    "US78463V1070": [["ทองคำแท่ง (Gold bullion)", 100.0]],   # SPDR Gold Shares
    "US98149E3036": [["ทองคำแท่ง (Gold bullion)", 100.0]],   # SPDR Gold MiniShares
    "US4642851053": [["ทองคำแท่ง (Gold bullion)", 100.0]],   # iShares Gold Trust
    "US46438F1012": [["บิตคอยน์ (Bitcoin)", 100.0]],         # iShares Bitcoin Trust
    "US46438R1059": [["อีเธอเรียม (Ether)", 100.0]],          # iShares Ethereum Trust
    "US91232N2071": [["สัญญาซื้อขายล่วงหน้าน้ำมันดิบ WTI", 100.0]],  # United States Oil Fund
}


def run_etf(feeders):
    res = {}
    isins = sorted({f["isin"] for f in feeders.values() if f["isin"]})
    for i in isins:
        if i in SINGLE: res[i] = {"top": SINGLE[i], "src": "single", "asof": None}
    names = {}
    for f in feeders.values():
        if f["isin"]: names.setdefault(f["isin"], f["master"].upper())
    cand = [i for i in isins if i not in res and i.startswith("US") and re.search(r"INVESCO|POWERSHARES|SPDR|STATE STREET|SELECT SECTOR", names.get(i, ""))]
    tick = isin_to_ticker(cand)
    log(f"• ETF ที่ลองดึงจากผู้ออก {len(cand)} ตัว · ได้ ticker {len(tick)}")
    for i in cand:
        t = tick.get(i)
        if not t: continue
        nm = names.get(i, "")
        try:
            d = invesco(t) if re.search(r"INVESCO|POWERSHARES", nm) else ssga(t)
            if d and d.get("top"):
                d["ticker"] = t; res[i] = d
                log(f"  {t:6s} {d['src']:20s} {d.get('asof')} {d['top'][0][0]} {d['top'][0][1]}")
            else:
                log(f"  {t:6s} ไม่มีรายการหลักทรัพย์")
        except Exception as e:
            log(f"  {t:6s} ดึงไม่ได้ ({str(e)[:80]})")
        time.sleep(1.0)
    return res


SECTORS = re.compile(r"^(information technology|technology|industrials?|health ?care|consumer discretionary|consumer staples|financials?|communication services?|"
                     r"telecommunication services?|energy|materials|utilities|real estate|cash( and equivalents| & others)?|others?|semiconductors?|software|"
                     r"banks?|insurance|media|retailing|capital goods|transportation|pharmaceuticals.*)$", re.I)


def clean(v):
    """ตัดผลที่อ่านผิด: ตารางกลุ่มอุตสาหกรรมที่ถูกอ่านเป็นหลักทรัพย์ ชื่อที่ขาดครึ่ง ตารางประเทศที่เป็นแค่ประเทศจดทะเบียนกองย่อย"""
    top = v.get("top") or []
    if top and sum(bool(SECTORS.match(n.strip())) for n, _ in top) >= max(2, len(top) // 2):
        top = []
    if top and sum(len(n.split()) <= 2 and re.fullmatch(r"(?i)(technology|micro devices|holdings?|group|semiconductor)?\s*(inc|corp|ltd|plc|co|sa|ag|nv)\.?", n.strip()) is not None for n, _ in top) >= 1:
        top = []
    ct = v.get("ctry") or []
    if ct and sum(p for c, p in ct if c in ("LU", "IE")) >= 20:
        ct = []
    out = dict(v)
    if top: out["top"] = top
    else: out.pop("top", None)
    if ct: out["ctry"] = ct
    else: out.pop("ctry", None)
    return out if (top or ct) else None


def main():
    feeders = load_feeders()
    log(f"• กอง feeder {len(feeders):,} โครงการ · กองทุนหลัก {len({f['isin'] for f in feeders.values() if f['isin']}):,} ตัว")
    etf = run_etf(feeders)
    log(f"• ได้ข้อมูลจากผู้ออก ETF/ทรัสต์ {len(etf)} ตัว")
    only = os.environ.get("ONLY")  # ทดสอบบางกอง
    fs_feeders = {p: f for p, f in feeders.items() if not only or p in only.split(",")}
    fs = run_factsheets(fs_feeders)
    log(f"• ได้ข้อมูลจาก factsheet {len(fs):,}/{len(fs_feeders):,} โครงการ "
        f"(top {sum('top' in v for v in fs.values())}, ประเทศ {sum('ctry' in v for v in fs.values())})")
    fs = {p: c for p, c in ((p, clean(v)) for p, v in fs.items()) if c}
    out = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "proj": {p: dict(v, isin=feeders[p]["isin"]) for p, v in sorted(fs.items())},
           "isin": dict(sorted(etf.items())),
           "p2i": {p: f["isin"] for p, f in sorted(feeders.items()) if f["isin"]}}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    # กันข้อมูลหาย: ถ้ารอบนี้ได้น้อยกว่ารอบก่อนมาก (เช่นเว็บ ก.ล.ต. ล่ม) ให้คงของเดิมที่ยังไม่ได้ใหม่ไว้
    if os.path.exists(OUT) and not only:
        try:
            old = json.load(open(OUT, encoding="utf-8"))
            if len(fs) < 0.7 * len(old.get("proj", {})):
                log(f"  ได้น้อยกว่ารอบก่อน ({len(fs)} < {len(old['proj'])}): เติมของเดิม")
                for p, v in old.get("proj", {}).items(): out["proj"].setdefault(p, v)
            for i, v in old.get("isin", {}).items(): out["isin"].setdefault(i, v)
        except Exception:
            pass
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    log(f"• เขียน {OUT} ({os.path.getsize(OUT) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
