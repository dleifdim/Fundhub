"""เก็บสำเนา factsheet ของ ก.ล.ต. ไว้บน Cloudflare R2 สำหรับกองที่ไม่มีไฟล์ย่อบนเว็บ บลจ.

เหตุผล: เว็บ ก.ล.ต. ส่งไฟล์เป็น application/octet-stream เบราว์เซอร์จึงดาวน์โหลดแทนการเปิดดู
สำเนาบน R2 ส่งเป็น application/pdf + inline จึงเปิดดูในเบราว์เซอร์ได้

- อัปโหลดเฉพาะไฟล์ที่ ETag เปลี่ยน (ดูจาก fs/manifest.json บน R2)
- เขียน site/fsmirror.json = {"base": URL, "files": [ชื่อไฟล์ เช่น M0002_2560]} ให้หน้าเว็บรู้ว่ากองไหนมีสำเนา
ต้องมี env: R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_PUBLIC (URL สาธารณะของ bucket)
"""
import json, os, re, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = "https://dleifdim.github.io/Fundhub/data"
BUCKET = os.environ.get("R2_BUCKET", "fundhub-factsheet")
PUBLIC = os.environ.get("R2_PUBLIC", "").rstrip("/")
OUT = os.path.join(os.path.dirname(__file__), "..", "site", "fsmirror.json")
UA = "FundHub/1.0 (Thai mutual fund info site; https://dleifdim.github.io/Fundhub/)"
SEC = re.compile(r"^https://secdocumentstorage\.blob\.core\.windows\.net/fundfactsheet/([A-Za-z0-9_]+)\.pdf$")

# บลจ. ที่ปุ่ม Factsheet เปิดไฟล์ย่อบนเว็บ บลจ. ได้อยู่แล้ว (ตรงกับ amcFs ใน index.html)
DIRECT = {"KAsset", "Krungsri", "KTAM", "ONEAM", "BBLAM", "SCBAM", "Asset Plus", "Principal", "MFC", "LHFund"}


def log(*a):
    print(*a, flush=True)


def req(url, method="GET", tries=3, timeout=60):
    last = None
    for i in range(tries):
        try:
            r = urllib.request.Request(url, method=method, headers={"User-Agent": UA})
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                return resp.headers, (resp.read() if method == "GET" else b"")
        except Exception as e:
            last = e
            time.sleep(2 * (i + 1))
    raise last


def load_js(url):
    t = req(url)[1].decode("utf-8")
    return t


def funds():
    t = load_js(f"{BASE}/fund_index.js")
    d = json.loads(t[t.index("{"):t.rindex("}") + 1])
    C = {k: i for i, k in enumerate(d["meta"]["cols"])}
    amcs = {k: v[0] for k, v in d["meta"]["amcs"].items()}
    nb = d["meta"].get("buckets", 256)
    rows = [{"code": r[C["code"]], "amc": amcs.get(r[C["amc"]], r[C["amc"]]), "pdf": r[C["pdf"]] or ""} for r in d["rows"]]
    det = {}

    def one(i):
        try:
            s = load_js(f"{BASE}/detail/b{i:02d}.js")
            j = s.find('", {')
            return json.loads(s[j + 3:s.rindex("}") + 1]) if j >= 0 else {}
        except Exception:
            return {}
    with ThreadPoolExecutor(8) as ex:
        for part in ex.map(one, range(nb)):
            det.update(part)
    return rows, det


def wanted(rows, det, fsl, broken=()):
    out = set()
    for r in rows:
        m = SEC.match(r["pdf"])
        if not m:
            continue
        if r["code"] in broken:   # ลิงก์บนเว็บ บลจ. เสีย (tools/check_fslinks.py): ใช้สำเนาแทน
            out.add(m.group(1))
            continue
        if r["code"] in fsl or r["amc"] in DIRECT:
            continue
        au = ((det.get(r["code"], {}).get("urls") or [{}])[0].get("amc_url_factsheet") or "")
        if r["amc"] == "UOBAM" and re.search(r"uobam\.co\.th/(th|en)/mutual-fund/\d+", au, re.I):
            continue
        if r["amc"] == "KKPAM" and re.search(r"AM(%20|\s)+Sum(%20|\s)", au, re.I):
            continue
        out.add(m.group(1))
    return out


def aws(*args, body=None):
    raw = os.environ["R2_ACCOUNT_ID"]
    m = re.search(r"[0-9a-f]{32}", raw, re.I)   # ใส่มาเป็น endpoint เต็มก็ได้
    acct = m.group(0) if m else raw.strip()
    cmd = ["aws", "s3api", *args, "--endpoint-url", f"https://{acct}.r2.cloudflarestorage.com", "--region", "auto"]
    return subprocess.run(cmd, check=True, capture_output=True, text=True)


def main():
    if not (PUBLIC and os.environ.get("R2_ACCOUNT_ID")):
        sys.exit("ขาด R2_PUBLIC หรือ R2_ACCOUNT_ID")
    fsl = {}
    try:
        fsl = json.load(open(os.path.join(os.path.dirname(__file__), "..", "site", "fslinks.json"), encoding="utf-8")).get("links", {})
    except Exception:
        pass
    broken = set()
    try:
        broken = set(json.load(open(os.path.join(os.path.dirname(__file__), "..", "site", "fsbroken.json"), encoding="utf-8")).get("codes", []))
    except Exception:
        pass
    rows, det = funds()
    need = sorted(wanted(rows, det, fsl, broken))
    log(f"ต้องมีสำเนา {len(need)} ไฟล์")
    try:
        manifest = json.loads(req(f"{PUBLIC}/fs/manifest.json?t={int(time.time())}")[1])
    except Exception:
        manifest = {}
    limit = int(os.environ.get("LIMIT", "0") or 0)
    if limit:
        need = need[:limit]

    def check(name):
        u = f"https://secdocumentstorage.blob.core.windows.net/fundfactsheet/{name}.pdf"
        try:
            h, _ = req(u, "HEAD", tries=2, timeout=30)
            return name, (h.get("ETag") or "").strip('"'), None
        except Exception as e:
            return name, None, str(e)
    with ThreadPoolExecutor(6) as ex:
        heads = list(ex.map(check, need))

    ok, bad = {}, []
    stats = {"up": 0, "bytes": 0}
    os.makedirs("/tmp/fs", exist_ok=True)
    todo = []
    for name, etag, err in heads:
        if not etag:
            if name in manifest:
                ok[name] = manifest[name]
            bad.append(f"{name}: {err}")
        elif manifest.get(name) == etag:
            ok[name] = etag
        else:
            todo.append((name, etag))
    log(f"ไฟล์ที่ต้องอัปโหลดใหม่ {len(todo)}")

    def save_manifest():
        open("/tmp/fs/manifest.json", "w").write(json.dumps(ok, separators=(",", ":")))
        aws("put-object", "--bucket", BUCKET, "--key", "fs/manifest.json", "--body", "/tmp/fs/manifest.json",
            "--content-type", "application/json", "--cache-control", "no-cache")

    def upload(item):
        name, etag = item
        try:
            u = f"https://secdocumentstorage.blob.core.windows.net/fundfactsheet/{name}.pdf"
            data = req(u, timeout=120)[1]
            if not data.startswith(b"%PDF"):
                raise ValueError("ไม่ใช่ PDF")
            p = f"/tmp/fs/{name}.pdf"
            open(p, "wb").write(data)
            aws("put-object", "--bucket", BUCKET, "--key", f"fs/{name}.pdf", "--body", p,
                "--content-type", "application/pdf", "--content-disposition", f'inline; filename="{name}.pdf"',
                "--cache-control", "public, max-age=3600")
            os.remove(p)
            return name, etag, len(data), None
        except Exception as e:
            return name, None, 0, str(getattr(e, "stderr", "") or e)[:200]
    with ThreadPoolExecutor(4) as ex:
        for i, (name, etag, n, err) in enumerate(ex.map(upload, todo), 1):
            if etag:
                ok[name] = etag
                stats["up"] += 1
                stats["bytes"] += n
            else:
                if name in manifest:
                    ok[name] = manifest[name]
                bad.append(f"{name}: {err}")
            if not limit and i % 50 == 0:
                save_manifest()   # เก็บความคืบหน้า เผื่อรันไม่จบ
                log(f"  ... {i}/{len(todo)}")
    up, total = stats["up"], stats["bytes"]
    if not limit:
        save_manifest()
        json.dump({"base": f"{PUBLIC}/fs/", "files": sorted(ok)}, open(OUT, "w", encoding="utf-8"), separators=(",", ":"))
    log(f"อัปโหลดใหม่ {up} ไฟล์ ({total/1e6:.1f} MB) · มีสำเนาทั้งหมด {len(ok)} · ผิดพลาด {len(bad)} {bad[:5]}")


if __name__ == "__main__":
    main()
