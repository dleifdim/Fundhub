"""ตรวจว่าข้อมูลบนเว็บ Fund Hub ยังสดอยู่ไหม แล้วเปิด/อัปเดต/ปิด issue แจ้งเตือนใน repo

GitHub ส่งอีเมลหรือแจ้งเตือนในแอปถึงเจ้าของ repo เมื่อมี issue ใหม่หรือมีความเห็นใหม่
ใช้ env: GH_TOKEN, GITHUB_REPOSITORY · DRY=1 = พิมพ์ผลอย่างเดียว ไม่แตะ issue
"""
import json, os, subprocess, sys, urllib.request
from datetime import datetime, timedelta, timezone

SITE = "https://dleifdim.github.io/Fundhub/"
BKK = timezone(timedelta(hours=7))
NOW = datetime.now(timezone.utc)
TITLE = "⚠ ข้อมูลบนเว็บ Fund Hub ไม่อัปเดต"
REPO = os.environ.get("GITHUB_REPOSITORY", "dleifdim/Fundhub")


def fetch(url, js=False):
    req = urllib.request.Request(url + ("&" if "?" in url else "?") + "t=" + str(int(NOW.timestamp())),
                                 headers={"User-Agent": "fundhub-health"})
    t = urllib.request.urlopen(req, timeout=60).read().decode("utf-8-sig")
    if js:
        t = t[t.index("{"):t.rindex("}") + 1]
    return json.loads(t)


def ago(dt):
    h = (NOW - dt).total_seconds() / 3600
    return f"{h:.0f} ชั่วโมง" if h < 48 else f"{h / 24:.1f} วัน"


def gh(*args, inp=None):
    return subprocess.run(["gh", *args], input=inp, capture_output=True, text=True)


problems, notes = [], []

# 1) ข้อมูลกองทุน (จันทร์–ศุกร์ 05:47 / 09:32 / 17:32 และทุกวัน 08:17 / 18:47 · เกิน 26 ชม. แปลว่าพลาดอย่างน้อย 2 รอบ)
try:
    idx = fetch(SITE + "data/fund_index.js", js=True)
    gen = datetime.fromisoformat(idx["meta"]["generated_at"].replace("Z", "+00:00"))
    c = idx["meta"]["cols"]
    nav_i = c.index("nav")
    n, nv = len(idx["rows"]), sum(1 for r in idx["rows"] if r[nav_i])
    line = f"ข้อมูลกองทุนอัปเดตล่าสุด {gen.astimezone(BKK):%d/%m/%Y %H:%M} น. ({ago(gen)}ก่อน) · {n:,} กอง มี NAV {nv:,} กอง"
    if NOW - gen > timedelta(hours=14) and not os.environ.get("DRY"):
        # พลาดรอบตามเวลา: สั่งรอบดึงข้อมูลให้เอง (ถ้ายังไม่มีรอบที่รอ/กำลังรัน)
        busy = gh("api", f"repos/{REPO}/actions/workflows/update-cloud.yml/runs?per_page=5", "-q",
                  '[.workflow_runs[] | select(.status != "completed")] | length').stdout.strip()
        if busy in ("", "0"):
            r = gh("api", "-X", "POST", f"repos/{REPO}/actions/workflows/update-cloud.yml/dispatches", "-f", "ref=main")
            notes.append("ข้อมูลเก่าเกิน 14 ชั่วโมง สั่งรอบดึงข้อมูลให้แล้ว" + ("" if r.returncode == 0 else f" (สั่งไม่สำเร็จ: {r.stderr.strip()[:200]})"))
        else:
            notes.append("ข้อมูลเก่าเกิน 14 ชั่วโมง มีรอบดึงข้อมูลกำลังรันอยู่")
    if NOW - gen > timedelta(hours=26):
        problems.append(line + " → เก่าเกิน 26 ชั่วโมง")
    else:
        notes.append(line)
    if n < 4000 or nv < 3000:
        problems.append(f"จำนวนกองบนเว็บน้อยผิดปกติ ({n:,} กอง, มี NAV {nv:,})")
except Exception as e:
    problems.append(f"อ่านข้อมูลกองทุนบนเว็บไม่ได้: {e}")

# 2) รอบดึงข้อมูลล่าสุดบนเครื่อง GitHub
try:
    r = gh("api", f"repos/{REPO}/actions/workflows/update-cloud.yml/runs?per_page=4",
           "-q", "[.workflow_runs[] | {c: .conclusion, s: .status, t: .created_at, u: .html_url, e: .event}]")
    runs = json.loads(r.stdout or "[]")
    done = [x for x in runs if x["s"] == "completed"]
    if done and done[0]["c"] != "success":
        problems.append(f"รอบดึงข้อมูลล่าสุดบนเครื่อง GitHub ไม่สำเร็จ ({done[0]['c']}) {done[0]['u']}")
    elif done:
        notes.append(f"รอบดึงข้อมูลล่าสุด: สำเร็จ ({done[0]['t']})")
except Exception as e:
    notes.append(f"อ่านสถานะรอบดึงข้อมูลไม่ได้: {e}")

# 3) วันหยุดกองทุน (ดึงทุกวันจันทร์และพฤหัส · เกิน 5 วันแปลว่าพลาด)
try:
    hol = fetch(SITE + "holidays/holidays.json")
    gen = datetime.fromisoformat(hol["generated"].replace("Z", "+00:00"))
    stale = sorted(k for k, v in hol.get("sources", {}).items() if v.get("stale"))
    line = f"วันหยุดกองทุนอัปเดต {ago(gen)}ก่อน · {len(hol.get('proj', {})):,} โครงการ"
    if NOW - gen > timedelta(days=5):
        problems.append(line + " → เก่าเกิน 5 วัน")
    else:
        notes.append(line)
    if stale:
        notes.append("บลจ. ที่รอบล่าสุดดึงวันหยุดไม่ได้ (ใช้ข้อมูลเดิม): " + ", ".join(stale))
    none = sorted(k for k in hol.get("failed", {}) if k not in hol.get("sources", {}))
    if none:
        notes.append("บลจ. ที่ยังไม่มีข้อมูลวันหยุดเลย (หน้ากองลิงก์ไปปฏิทินของ บลจ. แทน): " + ", ".join(none))
    old = sorted(k for k, v in hol.get("sources", {}).items()
                 if v.get("asof") and not v.get("manual") and (NOW.astimezone(BKK).date() - datetime.fromisoformat(v["asof"]).date()).days > 14)
    last = {}
    for rows in hol.get("proj", {}).values():
        for d, _, a in rows:
            last[a] = max(last.get(a, ""), d)
    for k, v in hol.get("sources", {}).items():
        if v.get("manual"):   # มาจากหน้าที่เจ้าของบันทึกเอง ไม่อัปเดตเอง
            line = f"วันหยุดของ {k} มาจากไฟล์ที่บันทึกเมื่อ {v['asof']} มีถึง {last.get(k, '-')}"
            if last.get(k, "") < (NOW + timedelta(days=14)).date().isoformat():
                problems.append(line + " → ต้องบันทึกหน้าปฏิทินใหม่")
            elif (NOW.astimezone(BKK).date() - datetime.fromisoformat(v["asof"]).date()).days > 60:
                problems.append(line + " เกิน 60 วันแล้ว วันหยุดต่างประเทศที่ประกาศเพิ่มจะยังไม่ขึ้นเว็บ → ต้องอ่านหน้าปฏิทินใหม่")
            else:
                notes.append(line)
    if old:
        problems.append("วันหยุดของ บลจ. ที่ดึงใหม่ไม่ได้เกิน 14 วัน: " + ", ".join(old))
except Exception as e:
    problems.append(f"อ่านไฟล์วันหยุดกองทุนไม่ได้: {e}")

# 4) ข่าวเช้า (แผนกข่าวเขียนเข้า site/news/ ทุกวันทำการ · เผื่อวันหยุดยาว เกิน 5 วันแปลว่าหยุดไป)
try:
    news = fetch(SITE + "news/latest.json")
    d = datetime.fromisoformat(news["date"]).replace(tzinfo=BKK)
    line = f"ข่าวเช้าฉบับล่าสุดวันที่ {d:%d/%m/%Y}"
    if NOW.astimezone(BKK).date() - d.date() > timedelta(days=5):
        problems.append(line + " → เก่าเกิน 5 วัน")
    else:
        notes.append(line)
except Exception as e:
    notes.append(f"อ่านข่าวเช้าไม่ได้: {e}")

if os.environ.get("TEST_ALERT"):
    problems.append("ทดสอบระบบแจ้งเตือน (ไม่ใช่ปัญหาจริง) · issue นี้จะถูกปิดในรอบตรวจถัดไป")
stamp = NOW.astimezone(BKK).strftime("%d/%m/%Y %H:%M")
body = (f"ตรวจเมื่อ {stamp} น.\n\n**ที่ต้องดู**\n" + "\n".join(f"- {p}" for p in problems) +
        "\n\n**ส่วนที่ปกติ**\n" + "\n".join(f"- {n}" for n in notes) +
        f"\n\nเว็บ: {SITE}\nissue นี้ปิดเองเมื่อข้อมูลกลับมาปกติ")
print(body if problems else "ปกติทั้งหมด\n" + "\n".join(notes))

if os.environ.get("DRY"):
    sys.exit(0)
r = gh("issue", "list", "-R", REPO, "--state", "open", "--search", f"in:title \"{TITLE}\"", "--json", "number,title")
open_issues = [i for i in json.loads(r.stdout or "[]") if i["title"] == TITLE]
if problems:
    if open_issues:
        gh("issue", "comment", str(open_issues[0]["number"]), "-R", REPO, "--body-file", "-", inp=body)
    else:
        gh("issue", "create", "-R", REPO, "--title", TITLE, "--body-file", "-", inp=body)
else:
    for i in open_issues:
        gh("issue", "close", str(i["number"]), "-R", REPO, "--comment", f"ข้อมูลกลับมาปกติแล้ว (ตรวจเมื่อ {stamp} น.)\n\n" + "\n".join(f"- {n}" for n in notes))
