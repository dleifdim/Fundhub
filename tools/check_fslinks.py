"""เช็กลิงก์ factsheet ย่อบนเว็บ บลจ. ที่ปุ่ม "เปิดดู Factsheet" ใช้ (ทำซ้ำตรรกะ amcFs ใน site/index.html)

ผล: site/fsbroken.json = {"checked": เวลา, "codes": [รหัสกองที่ลิงก์เสีย], "unknown": จำนวนที่เช็กไม่ได้}
- เสีย = ตอบ 404/410 หรือได้หน้าเว็บแทน PDF
- เว็บที่ปฏิเสธเครื่องของ GitHub (401/403/429) หรือเชื่อมต่อไม่ได้ ถือว่า "ไม่ทราบ" และใช้ลิงก์เดิมต่อ ไม่หาทางเลี่ยง
กองที่ลิงก์เสีย tools/mirror_fs.py จะเก็บสำเนา factsheet ของ ก.ล.ต. ไว้บน R2 แล้วหน้าเว็บจะใช้สำเนาแทน
"""
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(__file__))
from mirror_fs import funds, UA  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..", "site")
OUT = os.path.join(ROOT, "fsbroken.json")
BAD_DOC = re.compile(r"pros|prospectus|q&a|_qa\b|_qa\.|full", re.I)
GOOD_DOC = re.compile(r"summary|fact|ffs|_sum", re.I)


def enc(s):
    return urllib.parse.quote(s, safe="-_.!~*'()")


def amc_link(code, amc, au, abbr, fsl):
    """คืน URL ไฟล์ย่อบนเว็บ บลจ. (เฉพาะที่เป็น PDF) ตรงกับ amcFs ใน index.html"""
    if code in fsl:
        return fsl[code].replace(" ", "%20")
    c = enc(code)
    if amc == "KAsset" or "kasikornasset.com" in au:
        return f"https://www.kasikornasset.com/FundDocument/Fund_Fact_Sheet/{c}.pdf"
    if amc == "Krungsri" or "krungsriasset.com" in au:
        return f"https://www.krungsriasset.com/DataWeb/AYFWeb/th/pdf/FFS_{c}_TH.pdf"
    if amc == "KTAM" or "ktam.co.th" in au:
        return f"https://www.ktam.co.th/document_fund/fundfactsheet/Factsheet_th_{c}.pdf"
    if amc == "ONEAM" or "one-asset.com" in au:
        return f"https://www.one-asset.com/doc_fund/Fund%20Summary%20Prospectus/{c}_summary_prospectus.pdf"
    if amc == "BBLAM":
        return ("https://www.bangkokbank.com/content/dam/bangkokbank/business-units/personal-banking/"
                f"save-and-invest/mutual-funds/fact-sheet/{re.sub(r'[^a-z0-9]', '', code.lower())}-factsheet-th.pdf")
    if amc == "SCBAM" or "scbam.com" in au:
        return f"https://www.scbam.com/funddoc/summary-prospectus/{c}_SUM.pdf"
    if amc == "Asset Plus":
        return f"https://aspdocumentsprd.blob.core.windows.net/public/PB_Fundfactsheet/{urllib.parse.quote(code, safe='')}_fundfactsheet.pdf"
    if amc == "Xspring":
        return None
    m = re.search(r"uobam\.co\.th/(?:th|en)/mutual-fund/(\d+)(?:[/?#]|$)", au, re.I)
    if m:
        return f"https://www.uobam.co.th/th/factsheet/amcs/999/funds/{m.group(1)}"
    if amc == "KKPAM":
        return au if re.search(r"AM(%20|\s)+Sum(%20|\s)", au, re.I) else None
    m = re.search(r"eastspring\.co\.th/.*[?&]fundcode=([A-Za-z0-9]+)(?:&|$)", au, re.I)
    if m:
        return f"https://www.eastspring.co.th/THDocs/FS/{m.group(1)}_03.pdf"
    if re.search(r"principal\.th/.*_Prospectus_Mini\.pdf$", au, re.I):
        return re.sub(r"_Prospectus_Mini\.pdf$", "_FFS.pdf", au, flags=re.I)
    if amc == "Principal" and abbr:
        return ("https://www.principal.th/sites/default/files/fund-documents/Thailand%20Site/"
                f"th_{enc(re.sub(r'\s+', '_', abbr.strip()))}_FFS.pdf")
    if re.search(r"documents\.mfcfund\.com/.*/Q&A/QA_", au, re.I):
        return re.sub(r"/Q&A/QA_", "/FactSheet/FS_", au, flags=re.I)
    if re.search(r"talisam\.co\.th/[^/?#]+/?$", au, re.I):
        return None
    if not au.startswith("https://") and not au.startswith("http://"):
        return None
    if BAD_DOC.search(au) and not GOOD_DOC.search(au):
        return None
    return au if re.search(r"\.pdf(\?|$)", au, re.I) else None


def check(url):
    """'ok' | 'broken' | 'unknown'"""
    try:
        r = urllib.request.Request(url, headers={"User-Agent": UA, "Range": "bytes=0-7"})
        with urllib.request.urlopen(r, timeout=25) as resp:
            head = resp.read(8)
            if head.startswith(b"%PDF"):
                return "ok"
            ct = resp.headers.get("Content-Type", "")
            return "broken" if "html" in ct.lower() else "unknown"
    except urllib.error.HTTPError as e:
        return "broken" if e.code in (404, 410) else "unknown"
    except Exception:
        return "unknown"


def main():
    rows, det = funds()
    fsl = {}
    try:
        fsl = json.load(open(os.path.join(ROOT, "fslinks.json"), encoding="utf-8")).get("links", {})
    except Exception:
        pass
    links = {}
    for r in rows:
        d = det.get(r["code"], {})
        au = ((d.get("urls") or [{}])[0].get("amc_url_factsheet") or "")
        u = amc_link(r["code"], r["amc"], au, d.get("abbr") or "", fsl)
        if u:
            links[r["code"]] = u
    by_url = defaultdict(list)
    for code, u in links.items():
        by_url[u].append(code)
    by_host = defaultdict(list)
    for u in by_url:
        by_host[urllib.parse.urlsplit(u).hostname].append(u)
    print(f"เช็ก {len(by_url)} ลิงก์ ({len(links)} กอง) จาก {len(by_host)} เว็บ", flush=True)

    result = {}

    def run_host(item):
        host, urls = item
        stat = defaultdict(int)
        streak = 0
        for u in urls:
            if streak >= 5:   # เว็บนี้ปฏิเสธหรือเชื่อมต่อไม่ได้ติดกัน: หยุดเช็กเว็บนี้ ใช้ลิงก์เดิม
                result[u] = "unknown"
                stat["skipped"] += 1
                continue
            s = check(u)
            result[u] = s
            stat[s] += 1
            streak = streak + 1 if s == "unknown" else 0
            time.sleep(0.5)   # ไม่ยิงถี่ใส่เว็บเดียว
        return host, dict(stat)
    with ThreadPoolExecutor(8) as ex:
        for host, stat in ex.map(run_host, by_host.items()):
            print(f"  {host}: {stat}", flush=True)

    broken = sorted(c for u, s in result.items() if s == "broken" for c in by_url[u])
    unknown = sum(len(by_url[u]) for u, s in result.items() if s == "unknown")
    json.dump({"checked": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "codes": broken, "unknown": unknown},
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"ลิงก์เสีย {len(broken)} กอง · เช็กไม่ได้ {unknown} กอง (ใช้ลิงก์เดิม)", flush=True)


if __name__ == "__main__":
    main()
