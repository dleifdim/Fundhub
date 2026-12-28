"""สร้างข่าวของ Fund Hub จากต้นฉบับไฟล์เดียว แล้วตรวจก่อนขึ้นเว็บ

ต้นฉบับ: news/YYYY-MM-DD.json (แผนกข่าวเขียน ดูวิธีเขียนใน wiki/news-desk.md)
ได้:     site/news/latest.json, full.json   หน้า #news, #news-full และกล่องข่าวในหน้ากองทุน
         site/news/index.html               ลิงก์สำหรับส่งลูกค้า (ฉบับล่าสุดเสมอ)
         site/news/YYYY-MM-DD/index.html    ฉบับของวันนั้น ลิงก์ไม่เปลี่ยน
         site/news/editions.json            รายชื่อฉบับย้อนหลัง

ใช้: python3 tools/news_build.py news/YYYY-MM-DD.json [--check]
พบข้อผิดพลาด = จบด้วย error และไม่เขียนไฟล์ใดเลย · --check = ตรวจอย่างเดียว
"""
import html, json, os, re, sys, urllib.request
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://dleifdim.github.io/Fundhub/"
BKK = timezone(timedelta(hours=7))
TONE = {"g": "บวก", "y": "กลาง", "r": "ระวัง"}
STANCE = ["Risk-off", "ระมัดระวัง", "กลาง", "Risk-on"]
STATUS = {"done": "เกิดขึ้นแล้ว", "effective": "มีผลแล้ว", "pending": "ยังไม่มีผล", "proposed": "ยังเป็นข้อเสนอ", "upcoming": "กำลังจะถึง",
          "data": "ตัวเลขประกาศแล้ว", "developing": "สถานการณ์ยังเปลี่ยนได้"}
# กลุ่มที่ต้องมีมุมมองทุกวัน (กลุ่มอื่นใส่เมื่อมีข่าว)
NEED = ["mm", "bond_s", "bond_m", "bond_l", "bond_g", "th_eq", "us_eq", "ndq", "semi", "jp", "krtw", "gold", "oil", "energy_eq", "mixed", "reit"]
D3 = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
DOW = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"]
BAN = [(r"ยังไม่ได้คัด|ยังไม่นำเข้าตาราง|รอบนี้|TODO|undefined|NaN", "ข้อความภายในหลุดมาถึงผู้อ่าน"),
       (r"กองทุนแนะนำ|แนะนำให้(ซื้อ|ขาย)|ควร(ซื้อ|ขาย)|น่าซื้อ|รับประกัน|การันตี|ห้ามพลาด|กำไรแน่", "คำชวนซื้อขายหรือรับรองผล"),
       (r"morningstar|มอร์นิ่งสตาร์|wealthmagik|finnomena", "แหล่งที่เจ้าของไม่ให้ใช้"),
       (r"morning.?brief", "อ้างถึงระบบข่าวเดิม")]
IN_FORCE = re.compile(r"(?<!ยังไม่)(มีผลแล้ว|มีผลบังคับใช้แล้ว|บังคับใช้แล้ว|ลงนามแล้ว)")
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")

err, warn = [], []
e = lambda s: html.escape(str(s), quote=True)
day = lambda s: date.fromisoformat(s)
short = lambda d, y=True: f"{d.day} {D3[d.month - 1]}" + (f" {d.year + 543}" if y else "")


def texts(x, path=""):
    if isinstance(x, str):
        yield path, x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield from texts(v, f"{path}.{k}" if path else k)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from texts(v, f"{path}[{i}]")


def nums(t):
    """ตัวเลขที่เป็นข้อเท็จจริง (มีทศนิยม หลักร้อยขึ้นไป หรือตามด้วย %) ไม่นับวันที่และเลขเล็ก"""
    out = set()
    for m in NUM.finditer(t):
        s = m.group().rstrip(",").replace(",", "")
        if "." in s or t[m.end():m.end() + 1] == "%" or (float(s) >= 100 and s not in ("500", "100", "225", "2569", "2570", "2026", "2027")):
            out.add(f"{float(s):g}" if float(s) < 1e6 else s)
    return out


def live_codes():
    t = urllib.request.urlopen(urllib.request.Request(SITE + "data/fund_index.js", headers={"User-Agent": "fundhub-news"}), timeout=60).read().decode("utf-8-sig")
    d = json.loads(t[t.index("{"):t.rindex("}") + 1])
    i = d["meta"]["cols"].index("code")
    return {r[i] for r in d["rows"]}


def intraday(n, D):
    """ข่าวที่เพิ่มหรือเปลี่ยนระหว่างวัน ต้องบอกผู้อ่านว่าอะไรใหม่ เมื่อไร"""
    up, now = n.get("updated", ""), datetime.now(BKK)
    log = n.get("changes", []) + n.get("corrections", [])
    marks = [(x["id"], x[k]) for x in n["stories"] for k in ("added", "changed") if x.get(k)]
    for w, t in [("made", n["made"]), ("updated", up or n["made"])] + [("changes/corrections", r[0]) for r in log] + marks:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
            err.append(f"{w}: เวลา {t} ต้องเป็น HH:MM")
        elif D == now.date() and t > now.strftime("%H:%M"):
            err.append(f"{w}: เวลา {t} ยังมาไม่ถึง")
        elif w != "made" and not n["made"] <= t <= (up or n["made"]):
            err.append(f"{w}: เวลา {t} ต้องอยู่ระหว่าง made กับ updated")
    if up and up not in [r[0] for r in log]:
        err.append(f"updated {up}: ต้องมีรายการเวลาเดียวกันใน changes (ข้อมูลใหม่) หรือ corrections (แก้ของผิด)")
    if log and not up:
        err.append("มี changes หรือ corrections แต่ไม่ได้ใส่ updated")
    for i, t in marks:
        if t not in [r[0] for r in n.get("changes", [])]:
            err.append(f"{i}: ใหม่เวลา {t} แต่ไม่มีรายการเวลานี้ใน changes")
    for x in n["stories"]:
        if x.get("added") and x["score"] < 4:
            err.append(f"{x['id']}: ข่าวเพิ่มระหว่างวันต้องมีคะแนน 4 ขึ้นไป")


def check(n, G, codes, prev, file_date):
    need = ["date", "made", "headline", "lead", "stance", "prices", "quick", "stories", "overview", "groups", "chains", "marketsEasy", "newsEasy",
            "flows", "flowsNote", "flowsEasy", "ideasLead", "ideasEasy", "cal", "calKeys", "calEasy", "talk", "bottom", "gloss", "unverified", "sources"]
    miss = [k for k in need if not n.get(k)]
    if miss:
        err.append("ขาดช่อง: " + ", ".join(miss))
        return
    D = day(n["date"])
    if n["date"] != file_date:
        err.append(f"date ในไฟล์ ({n['date']}) ไม่ตรงกับชื่อไฟล์ ({file_date})")
    if D != datetime.now(BKK).date():
        warn.append(f"ข่าวเป็นของวันที่ {n['date']} ไม่ใช่วันนี้")
    # ที่มา
    S = n["sources"]
    for k, s in S.items():
        if len(s) != 4 or not s[2].startswith("https://"):
            err.append(f"ที่มา {k} ต้องเป็น [สำนัก, หัวข้อ, https://…, YYYY-MM-DD]")
        elif day(s[3]) > D:
            err.append(f"ที่มา {k} ลงวันที่หลังวันของข่าว")
    dom = lambda ids: {urlsplit(S[i][2]).netloc.replace("www.", "") for i in ids if i in S}
    used = set()
    for name, items in (("prices", n["prices"]), ("stories", n["stories"]), ("flows", n["flows"])):
        for x in items:
            ids = x.get("src") or []
            used |= set(ids)
            lab = f"{name}: {x.get('n') or x.get('t')}"
            if not ids or any(i not in S for i in ids):
                err.append(lab + " → ไม่มีที่มา หรืออ้างรหัสที่มาที่ไม่มีในรายการ")
            elif name == "stories" and x["score"] >= 4 and len(dom(ids)) < 2:
                err.append(lab + " → ข่าวคะแนน 4 ขึ้นไปต้องมีที่มาอย่างน้อย 2 สำนัก")
            if name == "stories" and ids and all((D - day(S[i][3])).days > 4 for i in ids if i in S):
                warn.append(lab + " → ที่มาทุกชิ้นเก่าเกิน 4 วัน")
    # ราคา
    for p in n["prices"]:
        age = (D - day(p["date"])).days
        if age < 0 or age > 7:
            err.append(f"ราคา {p['n']} เป็นของวันที่ {p['date']} (ต้องไม่เก่าเกิน 7 วัน)")
        if p["dir"] not in (1, 0, -1) or p["c"].startswith("+") and p["dir"] < 0 or p["c"].startswith("−") and p["dir"] > 0:
            err.append(f"ราคา {p['n']}: เครื่องหมาย {p['c']} ไม่ตรงกับทิศทาง {p['dir']}")
        if re.match(r"-\d", p["c"]):
            err.append(f"ราคา {p['n']}: ใช้เครื่องหมายลบ − ไม่ใช่ขีด -")
    if not 9 <= sum(bool(p.get("fig")) for p in n["prices"]) <= 12:
        err.append("ต้องมีราคาที่ตั้ง fig 9–12 ตัว")
    # ข่าว
    ids = [x["id"] for x in n["stories"]]
    add = [x for x in n["stories"] if x.get("added")]
    if not 5 <= len(ids) - len(add) <= 7 or len(add) > 3 or len(set(ids)) != len(ids):
        err.append("ต้องมีข่าวเช้า 5–7 เรื่อง ข่าวเพิ่มระหว่างวัน (added) ไม่เกิน 3 เรื่อง และ id ไม่ซ้ำ")
    intraday(n, D)
    for x in n["stories"]:
        if x["status"] not in STATUS:
            err.append(f"{x['id']}: status ต้องเป็น {', '.join(STATUS)}")
        if x["status"] in ("pending", "proposed", "upcoming") and not x.get("when"):
            err.append(f"{x['id']}: เรื่องที่ยังไม่เกิดหรือยังไม่มีผลต้องบอกใน when ว่าเมื่อไร")
        for k in ("t", "short", "what", "why", "up", "down", "watch", "fund", "hit"):
            if not x.get(k):
                err.append(f"{x['id']}: ขาด {k}")
        if len(x["t"]) > 95:
            err.append(f"{x['id']}: หัวข้อยาว {len(x['t'])} ตัวอักษร (ไม่เกิน 95)")
        if prev and x["t"] in prev:
            err.append(f"{x['id']}: หัวข้อซ้ำกับฉบับก่อน ต้องเขียนว่าวันนี้มีอะไรใหม่")
    if len(n["headline"]) > 120:
        err.append(f"พาดหัวยาว {len(n['headline'])} ตัวอักษร (ไม่เกิน 120)")
    if len(n["quick"]) != 5:
        err.append("quick ต้องมี 5 ข้อ")
    if not any(x["status"] == "effective" for x in n["stories"]):
        for p, t in texts(n):
            if IN_FORCE.search(t):
                err.append(f"{p}: เขียนว่า “{IN_FORCE.search(t).group()}” แต่ไม่มีข่าวไหนที่ status เป็น effective")
    # กลุ่มกองทุน
    for k in [k for k in NEED if k not in n["groups"]]:
        err.append(f"groups ขาด {k} ({G[k]['name']})")
    rows = [("groups", k, v["tone"]) for k, v in n["groups"].items()] + [("overview", h[0], h[1]) for h in n["overview"]] + [(x["id"], h[0], h[1]) for x in n["stories"] for h in x.get("hit", [])]
    for where, k, t in rows:
        if k not in G or t not in TONE:
            err.append(f"{where}: ไม่รู้จักกลุ่มหรือมุมมอง {k}/{t}")
        elif k not in n["groups"]:
            err.append(f"{where}: กลุ่ม {k} ไม่มีใน groups")
        elif t != n["groups"][k]["tone"]:
            err.append(f"{where}: มุมมองของ {k} เป็น {TONE[t]} แต่ใน groups เป็น {TONE.get(n['groups'][k]['tone'])}")
    for k, v in n["groups"].items():
        if any(s not in ids for s in v.get("stories", [])):
            err.append(f"groups.{k}: อ้าง id ข่าวที่ไม่มี")
        if k in G and [c for c in G[k]["codes"] if c not in codes]:
            err.append(f"รหัสกองในกลุ่ม {k} ไม่มีในข้อมูลกองทุนแล้ว: {[c for c in G[k]['codes'] if c not in codes]} → รัน tools/news_funds.py")
    # ปฏิทิน
    now, last = datetime.now(BKK), ""
    for lab, rs in n["cal"]:
        for r in rs:
            t = datetime.fromisoformat(r[1])
            if t.utcoffset() != timedelta(hours=7) or r[1] < last:
                err.append(f"ปฏิทิน {r[3]}: เวลาต้องเป็น +07:00 และเรียงตามเวลา")
            last = r[1]
            if not lab.startswith(DOW[t.weekday()]) or f" {t.day} {D3[t.month - 1]}" not in lab:
                err.append(f"ปฏิทิน: หัววัน “{lab}” ไม่ตรงกับ {r[1]}")
            if re.fullmatch(r"\d\d:\d\d", r[0]) and r[0] != r[1][11:16]:
                err.append(f"ปฏิทิน {r[3]}: เวลา {r[0]} ไม่ตรงกับ {r[1]}")
            if r[5] and t > now:
                err.append(f"ปฏิทิน {r[3]}: ยังไม่ถึงเวลาแต่ใส่ตัวเลขจริงแล้ว")
    # ถ้อยคำ
    for p, t in texts(n):
        if p.startswith("sources."):
            if re.search(r"morningstar|wealthmagik|finnomena|dleifdim\.github\.io", t, re.I):
                err.append(f"{p}: แหล่งที่ไม่ให้ใช้")
            continue
        for rx, why in BAN:
            m = re.search(rx, t, re.I)
            if m:
                err.append(f"{p}: พบ “{m.group()}” ({why})")
        q = re.findall(r"[“\"]([^”\"]+)[”\"]", t)
        if any(len(x.split()) > 15 for x in q):
            err.append(f"{p}: คัดลอกคำพูดยาวเกิน 15 คำ")
    # ตัวเลขในส่วนสรุปต้องมาจากส่วนที่มีที่มากำกับ
    pool = set()
    for x in n["stories"]:
        for k in ("what", "why", "watch"):
            pool |= nums(x[k])
    for x in n["prices"]:
        pool |= nums(f"{x['v']} {x['c']} {x['mean']}")
    for x in n["flows"]:
        pool |= nums(x["amt"])
    pool |= nums(json.dumps([n["cal"], n["flowsNote"]], ensure_ascii=False))
    strict = {"headline", "lead", "quick", "stories", "changes"}
    for p, t in texts({k: v for k, v in n.items() if k not in ("sources", "prices", "flows", "cal", "flowsNote", "unverified", "gloss", "corrections")}):
        if re.search(r"\.(what|why|watch|change|src|id|when|added|changed)\b", p) and p.startswith(("stories", "groups")) and not p.endswith(".why") or re.search(r"stories\[\d+\]\.(what|why)", p):
            continue
        bad = nums(t) - pool
        if bad:
            (err if re.split(r"[.\[]", p)[0] in strict else warn).append(f"{p}: ตัวเลข {', '.join(sorted(bad))} ไม่มีในเนื้อข่าว ราคา หรือปฏิทินที่มีที่มา")
    for k in S:
        if k not in used and not re.search(rf"\b{re.escape(k)}\b", json.dumps(n.get("extraSrc", []))):
            warn.append(f"ที่มา {k} ไม่ได้ถูกอ้าง (ถ้าใช้กับปฏิทินให้ใส่ใน extraSrc)")


def fresh(x):
    """ป้ายข่าวที่เพิ่มหรือเปลี่ยนหลังฉบับเช้า"""
    return f"ใหม่ {x['added']} น." if x.get("added") else f"อัปเดต {x['changed']} น." if x.get("changed") else ""


def feeds(n, G):
    D, ids = day(n["date"]), [x["id"] for x in n["stories"]]
    ex = lambda k: ", ".join(G[k]["codes"])
    imp = lambda L: [[G[k]["name"], t, TONE[t], why, ex(k)] for k, t, why in L]
    st = lambda x: STATUS[x["status"]] + (" · " + x["when"] if x.get("when") else "")
    src = [[f"{s[0]}: {s[1]} ({short(day(s[3]), False)})", s[2]] for s in n["sources"].values()]
    order = sorted(n["groups"], key=lambda k: "gyr".index(n["groups"][k]["tone"]))
    note = "ตัวอย่างกองทุนเรียงตามขนาดกองทุน บลจ. ละ 1 กอง เฉพาะกองที่คนทั่วไปซื้อได้ ไม่ได้คัดว่ากองไหนดีกว่า"
    base = {"date": n["date"], "made": n["made"], "updated": n.get("updated", ""), "asof": n["asof"], "headline": n["headline"], "lead": n["lead"], "corrections": n.get("corrections", []), "changes": n.get("changes", [])}
    steps = [[1 if r[4] == 3 else 0, f"{DOW[(t := datetime.fromisoformat(r[1])).weekday()]} {short(t, False)}" + (f" {r[0]}" if ":" in r[0] else ""),
              r[3] + (f" · คาด {r[6]}" if r[6] else "") + (f" (ก่อนหน้า {r[7]})" if r[7] else "")] for _, rs in n["cal"] for r in rs if r[4] >= 2 and not r[5]][:7]
    latest = {**base, "stance": {"level": n["stance"]["level"], "label": STANCE[n["stance"]["level"]], "text": n["stance"]["reasons"][0]},
              "figs": [[f"{p['n']} ({p['asof']})", p["v"], p["c"], p["dir"]] for p in n["prices"] if p.get("fig")],
              "fignote": "ในวงเล็บคือวันหรือเวลาของราคา · 1 bps = 0.01%", "quick": n["quick"],
              "stories": [[x["score"], x["t"], x["short"], x["fund"], st(x), x["status"], fresh(x)] for x in n["stories"][:5]],
              "fundsNote": "มุมมองเป็นการประเมินจากข่าววันนี้ ไม่ใช่คำแนะนำซื้อขาย · " + note,
              "funds": [[G[k]["name"], n["groups"][k]["tone"], TONE[n["groups"][k]["tone"]], n["groups"][k]["why"], ex(k)] for k in order],
              "steps": steps, "sources": src, "full": SITE + "news/", "archive": SITE + "news/#past", "share": f"{SITE}news/{n['date']}/",
              "impacts": [imp(n["overview"])] + [imp(x["hit"]) for x in n["stories"][:5]]}
    views = {}
    for k, v in n["groups"].items():
        views.setdefault(G[k]["view"], []).append((G[k]["name"], v))
    vw = {}
    for a, L in views.items():
        tones = {v["tone"] for _, v in L}
        one = len(L) == 1
        vw[a] = [L[0][0] if one else " / ".join(x for x, _ in L), tones.pop() if len(tones) == 1 else "y",
                 L[0][1]["why"] if one else " · ".join(f"{x}: {v['why']}" for x, v in L), sorted({ids.index(s) for _, v in L for s in v.get("stories", [])})]
    full = {**base, "stance": {"level": n["stance"]["level"], "label": STANCE[n["stance"]["level"]], "reasons": n["stance"]["reasons"]},
            "markets": [[p["n"], p["v"], p["c"], f"{p['mean']} ({p['asof']})"] for p in n["prices"]], "chains": n["chains"], "marketsEasy": n["marketsEasy"],
            "stories": [{"s": x["score"], "status": st(x), "sk": x["status"], "new": fresh(x), **{k: x[k] for k in ("t", "what", "why", "up", "down", "watch")}, "tf": x.get("tf", ""),
                         "src": [[n["sources"][i][0], n["sources"][i][2]] for i in x["src"]]} for x in n["stories"]],
            "newsEasy": n["newsEasy"], "flows": [[f["n"], f["tone"], f["dir"], f["amt"]] for f in n["flows"]], "flowsNote": n["flowsNote"], "flowsEasy": n["flowsEasy"],
            "ideasLead": n["ideasLead"], "funds": [[G[k]["name"], n["groups"][k]["tone"], TONE[n["groups"][k]["tone"]], ex(k), n["groups"][k]["why"], n["groups"][k]["change"]] for k in order],
            "fundsNote": note, "ideasEasy": n["ideasEasy"], "next": [], "cal": n["cal"], "calKeys": n["calKeys"], "calEasy": n["calEasy"], "talk": n["talk"], "bottom": n["bottom"],
            "gloss": n["gloss"], "unverified": n["unverified"], "sources": src, "share": latest["share"], "views": vw}
    return latest, full


def page(n, G, editions, dated):
    """หน้าข่าวสำหรับลูกค้า: HTML สำเร็จรูป เปิดได้โดยไม่ต้องรอโหลดข้อมูล ไม่มีส่วน "คุยกับลูกค้า" """
    tpl = open(os.path.join(ROOT, "tools", "news_page.html"), encoding="utf8").read()
    D = day(n["date"])
    up = "../../" if dated else "../"
    S = n["sources"]
    tag = lambda t: f'<span class="tag {t}">{TONE[t]}</span>'
    fund = lambda k: " ".join(f'<a class="fc" href="{up}#f={quote(c, safe="")}">{e(c)}</a>' for c in G[k]["codes"])
    cls = lambda d: "up" if d > 0 else "dn" if d < 0 else ""
    url = f"{SITE}news/{n['date']}/"
    def srcs(ids):
        names = [S[i][0] for i in ids]
        nth = lambda k: f" ({names[:k + 1].count(names[k])})" if names.count(names[k]) > 1 else ""
        return " · ".join(f'<a href="{e(S[i][2])}" target="_blank" rel="noopener">{e(S[i][0])}{nth(k)}</a>' for k, i in enumerate(ids))
    chip = lambda x: f'<span class="st {x["status"]}">{e(STATUS[x["status"]] + (" · " + x["when"] if x.get("when") else ""))}</span>'
    story = "".join(f"""<article class="story" id="{e(x['id'])}"><div class="sh"><span class="no">{i}</span>{f'<span class="st new">{fresh(x)}</span>' if fresh(x) else ''}{chip(x)}</div><h3>{e(x['t'])}</h3><p>{e(x['short'])}</p>
<ul class="hit">{''.join(f'<li>{tag(h[1])}<span><b>{e(G[h[0]]["name"])}</b> {e(h[2])}</span></li>' for h in x['hit'])}</ul>
<details><summary>อ่านรายละเอียด</summary><dl><dt>เกิดอะไรขึ้น</dt><dd>{e(x['what'])}</dd><dt>ทำไมจึงสำคัญ</dt><dd>{e(x['why'])}</dd><dt>อาจได้ประโยชน์</dt><dd>{e(x['up'])}</dd><dt>ต้องระวัง</dt><dd>{e(x['down'])}</dd><dt>ติดตามต่อ</dt><dd>{e(x['watch'])}</dd></dl></details>
<p class="src">ที่มา: {srcs(x['src'])}</p></article>""" for i, x in enumerate(n["stories"], 1))
    groups = ""
    for t, h in (("g", "ข่าววันนี้เป็นบวก"), ("r", "ข่าววันนี้ต้องระวัง"), ("y", "ผลยังไม่ชัด")):
        L = [k for k in n["groups"] if n["groups"][k]["tone"] == t]
        if L:
            groups += f'<div class="gcol"><h3>{tag(t)} {h}</h3>' + "".join(f'<div class="g"><b>{e(G[k]["name"])}</b><p>{e(n["groups"][k]["why"])}</p><p class="chg">มุมมองจะเปลี่ยนเมื่อ {e(n["groups"][k]["change"])}</p><div class="fcs">{fund(k)}</div></div>' for k in L) + "</div>"
    price = "".join(f'<tr><th scope="row">{e(p["n"])}<small>{e(p["asof"])}</small></th><td class="r"><b>{e(p["v"])}</b><small class="{cls(p["dir"])}">{e(p["c"])}</small></td><td class="mean">{e(p["mean"])}</td></tr>' for p in n["prices"])
    cal = "".join(f'<h3 class="cday">{e(lab)}</h3><ul class="cal">' + "".join(
        f'<li class="{"hi" if r[4] == 3 else ""}"><time>{e(r[0])}</time><div><b>{e(r[3])}</b><small>{" · ".join(e(a + " " + b) for a, b in (("ออกมา", r[5]), ("คาด", r[6]), ("ก่อนหน้า", r[7])) if b)}</small></div></li>' for r in rs) + "</ul>" for lab, rs in n["cal"])
    past = "".join(f'<li><a href="{up}news/{x["date"]}/">{e(DOW[day(x["date"]).weekday()])} {short(day(x["date"]))}</a><span>{e(x["headline"])}</span></li>' for x in editions)
    corr = "".join(f"<li><b>{e(a)}</b> {e(b)}</li>" for a, b in n.get("corrections", []))
    chg = "".join(f"<li><b>{e(a)} น.</b> {e(b)}</li>" for a, b in reversed(n.get("changes", [])))
    lv = n["stance"]["level"]
    V = {"TITLE": e(n["headline"]), "DESC": e(n["lead"][:200]), "URL": url if dated else SITE + "news/", "SHARE": url, "UP": up, "SITE": SITE,
         "DATE": f"{DOW[D.weekday()]} {short(D)}", "ISO": n["date"], "MADE": e(n["made"]) + (f" น. · อัปเดต {e(n['updated'])}" if n.get("updated") else ""), "ASOF": e(n["asof"]),
         "HEADLINE": e(n["headline"]), "LEAD": e(n["lead"]), "STANCE": e(STANCE[lv]), "DIAL": "".join(f'<i class="{"on" if i == lv else ""}"></i>' for i in range(4)),
         "REASONS": "".join(f"<li>{e(r)}</li>" for r in n["stance"]["reasons"]), "QUICK": "".join(f"<li><b>{e(a)}</b> {e(b)}</li>" for a, b in n["quick"]),
         "STORIES": story, "NSTORY": str(len(n["stories"])), "NEWSEASY": e(n["newsEasy"]), "GROUPS": groups, "PRICES": price, "MARKETSEASY": e(n["marketsEasy"]),
         "CAL": cal, "CALEASY": e(n["calEasy"]), "GLOSS": "".join(f"<dt>{e(a)}</dt><dd>{e(b)}</dd>" for a, b in n["gloss"]),
         "SOURCES": "".join(f'<li><a href="{e(s[2])}" target="_blank" rel="noopener">{e(s[0])}: {e(s[1])}</a> <small>{short(day(s[3]), False)}</small></li>' for s in S.values()),
         "UNVERIFIED": e(n["unverified"]), "CORR": f'<h3>แก้ไขข่าวฉบับนี้</h3><ul class="corr">{corr}</ul>' if corr else "", "CHANGES": f'<section id="changes"><h2>อัปเดตระหว่างวัน</h2><ul class="quick">{chg}</ul></section>' if chg else "", "PAST": past, "DATED": "1" if dated else ""}
    out = re.sub(r"\{\{(\w+)\}\}", lambda m: V[m.group(1)], tpl)
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    src = args[0]
    n = json.load(open(src, encoding="utf8"))
    G = json.load(open(os.path.join(ROOT, "tools", "news_funds.json"), encoding="utf8"))["groups"]
    out = os.path.join(ROOT, "site", "news")
    ed_p = os.path.join(out, "editions.json")
    editions = json.load(open(ed_p, encoding="utf8")) if os.path.exists(ed_p) else []
    before = [x for x in editions if x["date"] < n.get("date", "")]
    prev_p = os.path.join(ROOT, "news", before[0]["date"] + ".json") if before else ""
    prev = {x["t"] for x in json.load(open(prev_p, encoding="utf8"))["stories"]} if prev_p and os.path.exists(prev_p) else set()
    try:
        check(n, G, live_codes(), prev, os.path.basename(src)[:10])
    except (KeyError, IndexError, TypeError, ValueError) as x:
        err.append(f"โครงไฟล์ไม่ถูกต้อง: {type(x).__name__}: {x}")
    for w in warn:
        print("เตือน:", w)
    for x in err:
        print("ผิด:", x)
    if err:
        sys.exit(f"\nไม่ผ่าน {len(err)} ข้อ ยังไม่ได้เขียนไฟล์ขึ้นเว็บ")
    print(f"ผ่านการตรวจ (เตือน {len(warn)} ข้อ)")
    if "--check" in sys.argv:
        return
    n["stories"].sort(key=lambda x: x.get("added", ""), reverse=True)   # ข่าวที่เพิ่มระหว่างวันขึ้นก่อน ที่เหลือเรียงตามต้นฉบับ
    editions = sorted([x for x in editions if x["date"] != n["date"]] + [{"date": n["date"], "headline": n["headline"]}], key=lambda x: x["date"], reverse=True)
    latest, full = feeds(n, G)
    files = {f"{n['date']}/index.html": page(n, G, editions, True), "editions.json": json.dumps(editions, ensure_ascii=False, indent=1)}
    if editions[0]["date"] == n["date"]:   # แก้ฉบับเก่าไม่ทับฉบับล่าสุด
        files |= {"latest.json": json.dumps(latest, ensure_ascii=False, indent=1), "full.json": json.dumps(full, ensure_ascii=False, indent=1), "index.html": page(n, G, editions, False)}
    for p, t in files.items():
        os.makedirs(os.path.dirname(os.path.join(out, p)), exist_ok=True)
        open(os.path.join(out, p), "w", encoding="utf8").write(t + "\n")
        print("เขียน site/news/" + p, f"({len(t.encode()) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
