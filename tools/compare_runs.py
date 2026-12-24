"""เทียบข้อมูลที่ได้จาก 2 รอบ (เช่น PC vs เครื่อง GitHub): รายชื่อกอง, NAV ล่าสุด, ประวัติ NAV, รายละเอียดกอง"""
import json, os, sys, glob, collections

A, B = sys.argv[1], sys.argv[2]          # โฟลเดอร์ data ของแต่ละรอบ
NA, NB = os.environ.get("NAME_A", "A"), os.environ.get("NAME_B", "B")


def js(p):
    t = open(p, encoding="utf-8").read()
    return json.loads(t[t.index("{"):t.rindex("}") + 1])


def load(d):
    idx = js(os.path.join(d, "fund_index.js"))
    C = {k: i for i, k in enumerate(idx["meta"]["cols"])}
    rows = {r[C["code"]]: r for r in idx["rows"]}
    det, hist = {}, {}
    for f in glob.glob(os.path.join(d, "detail", "b*.js")):
        det.update(js(f))
    for f in glob.glob(os.path.join(d, "history", "b*.js")):
        hist.update(js(f))
    return idx["meta"], C, rows, det, hist


ma, Ca, ra, da, ha = load(A)
mb, Cb, rb, db, hb = load(B)
out = []
p = out.append
p(f"## เทียบข้อมูล {NA} กับ {NB}")
p(f"- สร้างเมื่อ: {NA} {ma.get('generated_at')} · {NB} {mb.get('generated_at')}")
p(f"- จำนวนกอง: {NA} {len(ra):,} · {NB} {len(rb):,}")
onlyA, onlyB = sorted(set(ra) - set(rb)), sorted(set(rb) - set(ra))
p(f"- มีเฉพาะ {NA}: {len(onlyA)} {onlyA[:15]}")
p(f"- มีเฉพาะ {NB}: {len(onlyB)} {onlyB[:15]}")
common = sorted(set(ra) & set(rb))

# คอลัมน์ในรายชื่อกองที่ต่างกัน
diffcol = collections.Counter(); ex = collections.defaultdict(list)
for c in common:
    for k, i in Ca.items():
        if k not in Cb: continue
        x, y = ra[c][i], rb[c][Cb[k]]
        if x != y:
            diffcol[k] += 1
            if len(ex[k]) < 3: ex[k].append(f"{c}: {str(x)[:40]} → {str(y)[:40]}")
p(f"\n### รายชื่อกอง (fund_index) {len(common):,} กองที่มีทั้งคู่")
p("คอลัมน์ที่ต่างกัน (จำนวนกอง): " + (", ".join(f"{k} {v}" for k, v in diffcol.most_common()) or "ไม่มี"))
for k, _ in diffcol.most_common(12):
    p(f"  - {k}: " + " | ".join(ex[k]))

# NAV ล่าสุดจากประวัติ
import datetime as dt
def last(h):
    n = (h or {}).get("n")
    if not n: return None, None, 0
    o = dt.date.fromisoformat(n[0]).toordinal() + sum(n[1])
    return dt.date.fromordinal(o).isoformat(), n[2][-1], len(n[2])
same = newer = older = valdiff = onlyhA = onlyhB = 0; firstd = collections.Counter(); exs = []; olds = []; news = []
for c in common:
    a, b = (ha.get(c) or {}), (hb.get(c) or {})
    a, b = (a if a.get("n") else None), (b if b.get("n") else None)
    if a and not b: onlyhA += 1; continue
    if b and not a: onlyhB += 1; continue
    if not a: continue
    (dA, vA, nA), (dB, vB, nB) = last(a), last(b)
    if a["n"][0] != b["n"][0]: firstd["ต่าง"] += 1
    if dA == dB:
        same += 1
        if vA and vB and abs(float(vA) - float(vB)) > 1e-4 * max(1, abs(float(vA))):
            valdiff += 1
            if len(exs) < 5: exs.append(f"{c} {dA}: {vA} vs {vB}")
    elif dB > dA:
        newer += 1; news.append(f"{c} {dA}→{dB}")
    else:
        older += 1; olds.append(f"{c} {dA}→{dB}")
p(f"\n### ประวัติ NAV")
p(f"- NAV ล่าสุดวันเดียวกัน {same:,} · {NB} ใหม่กว่า {newer:,} · {NB} เก่ากว่า {older:,}")
p(f"- {NB} เก่ากว่า: {olds[:40]}")
p(f"- {NB} ใหม่กว่า: {news[:40]}")
p(f"- วันเดียวกันแต่ค่า NAV ต่าง {valdiff} {exs}")
p(f"- มีประวัติเฉพาะ {NA} {onlyhA} · เฉพาะ {NB} {onlyhB} · วันเริ่มประวัติต่างกัน {firstd['ต่าง']:,} กอง")

# รายละเอียดกอง: ฟิลด์ไหนต่างบ่อย
fd = collections.Counter(); fex = collections.defaultdict(list); nd = 0
for c in common:
    x, y = da.get(c), db.get(c)
    if not x or not y: continue
    nd += 1
    for k in set(x) | set(y):
        if json.dumps(x.get(k), sort_keys=True, ensure_ascii=False) != json.dumps(y.get(k), sort_keys=True, ensure_ascii=False):
            fd[k] += 1
            if len(fex[k]) < 2: fex[k].append(f"{c}: {json.dumps(x.get(k), ensure_ascii=False)[:70]} → {json.dumps(y.get(k), ensure_ascii=False)[:70]}")
p(f"\n### รายละเอียดกอง (detail) {nd:,} กอง")
p("ฟิลด์ที่ต่าง (จำนวนกอง): " + (", ".join(f"{k} {v}" for k, v in fd.most_common(25)) or "ไม่มี"))
for k, _ in fd.most_common(10):
    p(f"  - {k}: " + " | ".join(fex[k]))
txt = "\n".join(out)
print(txt)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(txt + "\n")
