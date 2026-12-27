"""ดึงไฟล์ข้อมูลกองทุนจากเว็บที่เผยแพร่อยู่มาใส่ site/data ก่อนเผยแพร่หน้าเว็บใหม่ (ใช้ใน deploy-ui.yml)

ข้อมูลไม่อยู่ใน git การเผยแพร่หน้าเว็บจึงต้องคัดลอกข้อมูลชุดที่อยู่บนเว็บไปด้วย
- โหลดไม่สำเร็จ (เน็ตสะดุด เซิร์ฟเวอร์ล่ม ไฟล์ขาด): ลองซ้ำ ถ้ายังไม่ได้ให้จบด้วย error เว็บเดิมจะอยู่ครบเหมือนเดิม
- 404: ไม่มีไฟล์นี้บนเว็บอยู่แล้ว (กลุ่มที่ไม่มีกอง หรือไม่มี NAV) ข้ามได้ แต่ถ้าควรมีจะเตือนใน log
- ระหว่างดึง ถ้ารอบอัปเดตข้อมูลเผยแพร่ชุดใหม่พอดี: เริ่มดึงใหม่ เพื่อไม่ให้ข้อมูลสองชุดปนกัน
"""
import json, os, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = os.environ.get("BASE", "https://dleifdim.github.io/Fundhub/data").rstrip("/")
OUT = os.environ.get("OUT") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site", "data")
TRIES = 5
WAIT = float(os.environ.get("WAIT", "3"))


def get(path, bust=""):
    """คืนเนื้อไฟล์ หรือ None ถ้าเว็บตอบ 404"""
    last = None
    for i in range(TRIES):
        if i:
            time.sleep(WAIT * i)
        try:
            req = urllib.request.Request(f"{BASE}/{path}{bust}", headers={"User-Agent": "fundhub-deploy"})
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read()
            if not b.startswith(b"window.") or not b.rstrip().endswith((b";", b"}")):
                raise ValueError(f"เนื้อไฟล์ไม่ครบ ({len(b)} ไบต์)")
            return b
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            last = e
        except Exception as e:
            last = e
    raise RuntimeError(f"{path}: {last}")


def bucket(pid, n):
    """สูตรเดียวกับ bucket ใน fetch_all_funds.py และ bucketOf ในหน้าเว็บ"""
    h = 0
    for ch in pid:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return "b%02d" % (h % n)


def index():
    b = get("fund_index.js", f"?t={time.time_ns()}")
    if b is None:
        raise RuntimeError("ไม่พบ fund_index.js บนเว็บ")
    t = b.decode("utf-8")
    return b, json.loads(t[t.index("{"):t.rindex("}") + 1])


def pull():
    raw, d = index()
    meta = d["meta"]
    n, c = meta["buckets"], {k: i for i, k in enumerate(meta["cols"])}
    need = {f"detail/{bucket(r[c['proj_id']], n)}.js" for r in d["rows"]}
    need |= {f"history/{bucket(r[c['proj_id']], n)}.js" for r in d["rows"] if r[c["nav"]]}
    names = [f"{k}/b{i:02d}.js" for k in ("detail", "history") for i in range(n)]
    v = f"?t={time.time_ns()}"
    with ThreadPoolExecutor(8) as ex:
        files = dict(zip(names, ex.map(lambda p: get(p, v), names)))
    return raw, meta["generated_at"], need, files


def main():
    for _ in range(3):
        raw, gen, need, files = pull()
        if index()[1]["meta"]["generated_at"] == gen:
            break
        print("ข้อมูลบนเว็บเปลี่ยนระหว่างดึง เริ่มใหม่", flush=True)
        time.sleep(WAIT * 5)
    else:
        raise RuntimeError("ข้อมูลบนเว็บเปลี่ยนตลอดเวลาที่ดึง")
    lost = sorted(p for p in need if files.get(p) is None)
    if lost:
        print(f"::warning::บนเว็บไม่มีไฟล์ที่ควรมี {len(lost)} ไฟล์: {', '.join(lost[:20])} ให้รัน update-cloud.yml")
    have = {"fund_index.js": raw, **{p: b for p, b in files.items() if b is not None}}
    for p, b in have.items():
        f = os.path.join(OUT, p)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "wb") as fh:
            fh.write(b)
    print(f"ข้อมูลชุด {gen}: detail {sum(p.startswith('detail/') for p in have)} ไฟล์, "
          f"history {sum(p.startswith('history/') for p in have)} ไฟล์, ควรมีแต่ไม่มี {len(lost)}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"::error::ดึงข้อมูลจากเว็บไม่ครบ ไม่เผยแพร่ (เว็บเดิมยังใช้ได้ตามปกติ): {e}")
        sys.exit(1)
