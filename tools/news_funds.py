"""เลือกตัวอย่างกองทุนของแต่ละกลุ่มสินทรัพย์ในหน้าข่าว → tools/news_funds.json (รันเดือนละครั้ง หรือเมื่อ news_build.py แจ้งว่ารหัสหาย)

กติกาเดียวกันทุกกลุ่ม ไม่ใช่การคัดว่ากองไหนดีกว่า:
- กองที่คนทั่วไปซื้อได้ ไม่ใช่กองลดหย่อนภาษี กองมีกำหนดอายุ หรือกองที่ยังไม่มีข้อมูล
- เรียงตามขนาดกองทุนทั้งกอง (สูตร aumData ของหน้าเว็บ) บลจ. ละ 1 กอง ไม่เกิน 3 กองต่อกลุ่ม
การจัดกลุ่มใช้ assetOf, themes และ region ของหน้าเว็บจริง จะได้ตรงกับที่ผู้ใช้เห็น

ใช้: pip install -q playwright && python3 tools/news_funds.py
"""
import json, os
from datetime import datetime, timedelta, timezone
from playwright.sync_api import sync_playwright

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "news_funds.json")
SITE = os.environ.get("SITE", "https://dleifdim.github.io/Fundhub/")
# กลุ่ม: [ชื่อที่แสดง, กลุ่มในหน้ากองทุน (assetOf), เงื่อนไข JavaScript]
GROUPS = {
    "mm": ["ตลาดเงิน", "mm", "f.type==='mm'&&f.region==='th'"],
    "bond_s": ["ตราสารหนี้ระยะสั้น", "bond_s", "assetOf(f)==='bond_s'"],
    "bond_m": ["ตราสารหนี้ระยะกลาง", "bond_m", "assetOf(f)==='bond_m'"],
    "bond_l": ["ตราสารหนี้ระยะยาว", "bond_l", "assetOf(f)==='bond_l'"],
    "bond_g": ["ตราสารหนี้ต่างประเทศ", "bond_g", "assetOf(f)==='bond_g'&&f.master"],
    "th_eq": ["หุ้นไทย", "th_eq", "f.type==='eq_th'&&f.themes.includes('set50')"],
    "us_eq": ["หุ้นสหรัฐฯ", "us_eq", "f.type==='eq_fif'&&f.themes.includes('sp500')"],
    "ndq": ["หุ้นเทคโนโลยี (Nasdaq 100)", "us_tech", "f.type==='eq_fif'&&f.themes.includes('ndq')"],
    "semi": ["เซมิคอนดักเตอร์", "us_tech", "f.type==='eq_fif'&&f.themes.includes('semi')"],
    "jp": ["หุ้นญี่ปุ่น", "jp_kr", "f.type==='eq_fif'&&f.region==='jp'"],
    "krtw": ["หุ้นเกาหลี / ไต้หวัน", "jp_kr", "f.type==='eq_fif'&&f.region==='krtw'"],
    "cn": ["หุ้นจีน", "cn", "f.type==='eq_fif'&&f.region==='cn'"],
    "vn": ["หุ้นเวียดนาม", "vn", "f.type==='eq_fif'&&f.region==='vn'"],
    "in": ["หุ้นอินเดีย", "in", "f.type==='eq_fif'&&f.region==='in'"],
    "eu": ["หุ้นยุโรป", "eu", "f.type==='eq_fif'&&f.region==='eu'"],
    "global_eq": ["หุ้นทั่วโลก", "global_eq", "assetOf(f)==='global_eq'&&f.themes.length===0"],
    "health": ["หุ้นสุขภาพ", "health", "f.type==='eq_fif'&&f.themes.includes('health')"],
    "gold": ["ทองคำ", "gold", "f.type==='cmdty'&&f.themes.includes('gold')"],
    "oil": ["น้ำมัน", "energy", "f.type==='cmdty'&&f.themes.includes('energy')"],
    "energy_eq": ["หุ้นพลังงาน", "energy", "/^eq_/.test(f.type)&&f.themes.includes('energy')&&!f.themes.includes('clean')&&!/NUCLEAR|URANIUM|นิวเคลียร์|INFRA|PROPERTY/.test((f.en+f.name).toUpperCase())"],
    "mixed": ["กองทุนผสม", "mixed", "f.type==='mixed'"],
    "reit": ["อสังหาฯ / REIT", "reit", "f.type==='prop'&&f.themes.includes('reit')"],
}
JS = """async (G) => {
  const { funds, bucketOf, assetOf, aumData, aumNow, isUsd } = window.__fh();
  const ids = [...new Set(funds.map(bucketOf))];
  window.__HIST = window.__HIST || {};
  for (let i = 0; i < ids.length; i += 12) await Promise.all(ids.slice(i, i + 12).map((b) => __HIST[b] ? 0 : new Promise((ok) => {
    const s = document.createElement('script'); s.src = 'data/history/' + b + '.js'; s.onload = ok; s.onerror = ok; document.head.append(s); })));
  const out = {};
  for (const [k, [name, view, cond]] of Object.entries(G)) {
    const test = new Function('f', 'assetOf', 'return ' + cond);
    const L = funds.filter((f) => !f.inst && !f.tax && !f.term && !f.nofs && !f.ipo && f.nav && f.access !== 'restricted' && f.access !== 'unsure' && f.access !== 'online' && !isUsd(f) && test(f, assetOf))
      .map((f) => [f, aumData(f)]).filter((x) => x[1]);
    // กองเดียวกันหลายชนิดหน่วย: ใช้ชนิดที่ใหญ่สุดของโครงการ
    const own = (f) => aumNow(f)?.[1] || 0, seen = new Set(), pick = [];
    L.sort((a, b) => b[1].v - a[1].v || own(b[0]) - own(a[0]));
    for (const [f, a] of L) { if (seen.has(f.amc)) continue; seen.add(f.amc); pick.push([f.code, Math.round(a.v / 1e6), a.date]); if (pick.length === 3) break; }
    out[k] = { name, view, codes: pick.map((x) => x[0]), aum_mb: pick.map((x) => x[1]), aum_date: pick.map((x) => x[2]), of: L.length };
  }
  return out;
}"""

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_context(ignore_https_errors=True).new_page()
    # ตัวแปรของหน้าเว็บอยู่ในบล็อก { } เรียกจากข้างนอกไม่ได้ จึงเติมบรรทัดเปิดทางก่อนจบบล็อก เฉพาะในเบราว์เซอร์ตัวนี้
    tail = "addEventListener('hashchange', route);"
    def open_door(r):
        t = r.fetch().text()
        if t.count(tail) != 1:
            raise SystemExit("โครงสคริปต์ใน index.html เปลี่ยน ต้องแก้ tools/news_funds.py")
        r.fulfill(body=t.replace(tail, "window.__fh = () => ({ funds, META, bucketOf, assetOf, aumData, aumNow, isUsd });\n" + tail), content_type="text/html; charset=utf-8")
    pg.route(SITE, open_door)
    pg.goto(SITE, wait_until="load")
    pg.wait_for_function("window.__fh && __fh().funds.length > 4000", timeout=20000)
    g = pg.evaluate(JS, GROUPS)
    b.close()
bad = [k for k, v in g.items() if not v["codes"]]
if bad:
    raise SystemExit("ไม่พบกองในกลุ่ม: " + ", ".join(bad))
json.dump({"picked": datetime.now(timezone(timedelta(hours=7))).date().isoformat(), "groups": g}, open(OUT, "w", encoding="utf8"), ensure_ascii=False, indent=1)
for k, v in g.items():
    print(k, v["codes"], v["aum_mb"], v["of"])
