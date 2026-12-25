"""ลิงก์ Factsheet บนเว็บ บลจ. ที่สร้างจากรหัสกองตรง ๆ ไม่ได้ (ชื่อไฟล์เปลี่ยนตามวันที่) -> site/fslinks.json

หน้าเว็บใช้ไฟล์นี้ก่อนรูปแบบลิงก์ที่สร้างจากรหัสกอง
  Talis: หน้าเอกสารกองทุน https://www.talisam.co.th/{slug}-report/ มีลิงก์ "Fund Fact Sheet"
เพิ่ม บลจ. อื่นได้โดยเขียนฟังก์ชันคืน {code: url} แล้วใส่ใน ADAPTERS
"""
import json
import os
import re
import sys
import time
import html
import urllib.request
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from build_holidays import get, load_funds, log  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site", "fslinks.json")


def talis(rows):
    codes = [r["code"] for r in rows if r["amc"] == "Talis"]
    base = "https://www.talisam.co.th/"

    def one(code):
        slugs = []
        s = re.sub(r"\s+", "", code.lower())
        slugs.append(s)
        if "-" in s:
            slugs.append(s.rsplit("-", 1)[0])     # ชนิดหน่วย เช่น TLWORLD100-A -> tlworld100
        for sl in slugs:
            try:
                t = get(base + urllib.parse.quote(sl) + "-report/", tries=2, timeout=30).decode("utf-8", "ignore")
            except Exception:
                continue
            for m in re.finditer(r'<a[^>]+href="([^"]+\.pdf[^"]*)"[^>]*>(.*?)</a>', t, re.S | re.I):
                label = re.sub(r"<[^>]+>", " ", m.group(2))
                if re.search(r"fact\s*sheet|ส่วนสรุปข้อมูลสำคัญ", label, re.I):
                    return code, urllib.parse.urljoin(base, html.unescape(m.group(1)))
        return code, None

    out = {}
    with ThreadPoolExecutor(6) as ex:
        for code, u in ex.map(one, codes):
            if u:
                out[code] = u
    log(f"Talis: {len(out)}/{len(codes)} กอง")
    return out


def eastspring(rows):
    """หน้ารายชื่อกองบอกรหัสภายใน เช่น (ES-GRID) -> fundcode=SGI · ไฟล์ Factsheet อยู่ในหน้ากอง /THDocs/FS/..."""
    base = "https://www.eastspring.co.th"
    codes = {re.sub(r"\s+", " ", r["code"]).upper(): r["code"] for r in rows if r["amc"] == "Eastspring"}
    t = get(base + "/funds/mutual-funds", timeout=60).decode("utf-8", "ignore")
    pairs = {}
    for m in re.finditer(r'<a[^>]+href="([^"]*[?&]fundcode=[^"]+)"[^>]*>(.*?)</a>', t, re.S | re.I):
        txt = html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))
        mm = re.search(r"\(([^()]+)\)\s*$", re.sub(r"\s+", " ", txt).strip())
        if not mm:
            continue
        code = codes.get(mm.group(1).strip().upper())
        if code:
            pairs[code] = urllib.parse.urljoin(base, html.unescape(m.group(1)))
    log(f"Eastspring: หน้ารายชื่อมี {len(pairs)}/{len(codes)} กอง")

    def one(item):
        code, page = item
        q = urllib.parse.parse_qs(urllib.parse.urlparse(page).query).get("fundcode", [""])[0]
        try:
            d = get(page, tries=2, timeout=40).decode("utf-8", "ignore")
            m = re.search(r'href="([^"]*/THDocs/FS/[^"]+?_03\.pdf)"', d, re.I) or re.search(r'href="([^"]*/THDocs/FS/[^"]+?\.pdf)"', d, re.I)
            if m:
                return code, urllib.parse.urljoin(base, html.unescape(m.group(1)))
        except Exception:
            pass
        if re.fullmatch(r"[A-Za-z0-9]+", q):          # หน้าโหลดไม่ได้: ใช้รูปแบบชื่อไฟล์จากรหัสภายใน
            return code, f"{base}/THDocs/FS/{q}_03.pdf"
        return code, None

    out = {}
    with ThreadPoolExecutor(6) as ex:
        for code, u in ex.map(one, pairs.items()):
            if u:
                out[code] = u
    log(f"Eastspring: {len(out)}/{len(codes)} กอง")
    return out


def bblam(rows):
    """Factsheet ของ บลจ.บัวหลวง อยู่บนเว็บธนาคารกรุงเทพ: {รหัสตัวเล็กไม่มีขีด}-factsheet-th.pdf · ตรวจว่ามีไฟล์จริงก่อนเก็บ"""
    base = "https://www.bangkokbank.com/content/dam/bangkokbank/business-units/personal-banking/save-and-invest/mutual-funds/fact-sheet/"
    codes = [r["code"] for r in rows if r["amc"] == "BBLAM"]
    errs = []

    def one(code):
        u = base + re.sub(r"[^a-z0-9]", "", code.lower()) + "-factsheet-th.pdf"
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "FundHub/1.0", "Range": "bytes=0-1023"})
            with urllib.request.urlopen(req, timeout=30) as r:
                head = r.read(8)
            return code, u if head.startswith(b"%PDF") else None
        except urllib.error.HTTPError as e:
            if e.code != 404:
                errs.append(f"{code}: HTTP {e.code}")
            return code, None
        except Exception as e:
            errs.append(f"{code}: {e}")
            return code, None

    out = {}
    with ThreadPoolExecutor(6) as ex:
        for code, u in ex.map(one, codes):
            if u:
                out[code] = u
    log(f"BBLAM: {len(out)}/{len(codes)} กอง" + (f" · ผิดพลาด {len(errs)} เช่น {errs[:3]}" if errs else ""))
    return out


def phillip(rows):
    """ชื่อไฟล์มีเดือน เช่น PWIN-Factsheet-112026.pdf: อ่านจากหน้ากองบนเว็บ Phillip"""
    codes = [r["code"] for r in rows if r["amc"] == "Phillip"]
    out, errs = {}, []
    for code in codes:
        page = "https://www.phillipasset.co.th/net-value-detail-new/?code=" + urllib.parse.quote(code)
        try:
            t = get(page, tries=2, timeout=40).decode("utf-8", "ignore")
        except Exception as e:
            errs.append(f"{code}: {e}")
            continue
        links = re.findall(r'href="([^"]+\.pdf[^"]*)"', t, re.I)
        fs = [u for u in links if re.search(r"fact\s*-?sheet", u, re.I)]
        if fs:
            out[code] = urllib.parse.urljoin(page, html.unescape(fs[0]))
    log(f"Phillip: {len(out)}/{len(codes)} กอง" + (f" · ผิดพลาด {errs[:3]}" if errs else ""))
    return out


ADAPTERS = {"Talis": talis, "Eastspring": eastspring, "Phillip": phillip}   # BBLAM: เว็บธนาคารกรุงเทพตอบ 403 กับเครื่องของ GitHub จึงสร้างลิงก์จากรหัสกองในหน้าเว็บแทน


def main():
    rows = load_funds()
    old = {}
    if os.path.exists(OUT):
        try:
            old = json.load(open(OUT, encoding="utf-8")).get("links", {})
        except Exception:
            old = {}
    links = dict(old)
    for name, fn in ADAPTERS.items():
        try:
            got = fn(rows)
        except Exception as e:
            log(f"{name}: ผิดพลาด {e} (ใช้ข้อมูลเดิม)")
            continue
        if got:
            amc_codes = {r["code"] for r in rows if r["amc"] == name}
            links = {k: v for k, v in links.items() if k not in amc_codes}
            links.update(got)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "links": dict(sorted(links.items()))},
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    log(f"บันทึก {len(links)} ลิงก์ -> {OUT}")


if __name__ == "__main__":
    main()
