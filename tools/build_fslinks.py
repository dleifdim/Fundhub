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


ADAPTERS = {"Talis": talis}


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
