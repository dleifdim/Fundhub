# การเผยแพร่

| แก้อะไร | เกิดอะไรขึ้นหลัง push เข้า main |
|---|---|
| ไฟล์ใน `site/` | `deploy-ui.yml` ขึ้นเว็บเลย ใช้ข้อมูลชุดเดิมบนเว็บ |
| `fetch_all_funds.py`, `master_isin_manual.csv` | `update-cloud.yml` ดึงข้อมูลรอบใหม่ แล้วขึ้นเว็บ |
| `build_master.py`, `master_factsheet.py` | `master.yml` |
| `build_holidays.py`, `tools/build_fslinks.py` | `holidays.yml` |
| `tools/build_dividends.py` | `dividends.yml` |
| `tools/build_ytm.py` | `ytm.yml` |
| `README.md`, `reports/`, `wiki/` | ไม่ขึ้นเว็บ |

## กลไกสำคัญ
- ทุกงานที่เผยแพร่ (`deploy-ui`, `update-cloud`, `update`) รัน `tools/build_ret1.js` ก่อนใส่เลขเวอร์ชัน ได้ `data/ret1.js` ใหม่ทุกครั้ง
- `deploy-ui.yml` คัดลอก `data/` จากเว็บที่ใช้อยู่ เพราะข้อมูลไม่อยู่ใน git ทำใน `tools/pull_live_data.py`: ดาวน์โหลดไม่ครบจะลองซ้ำแล้วหยุด ไม่เผยแพร่ เว็บเดิมอยู่ครบ
- ไฟล์ที่เว็บตอบ 404 ข้ามได้ เพราะบางกลุ่มไม่มีกองหรือไม่มี NAV ถ้าควรมีแต่ไม่มีจะเตือนใน log ให้รัน `update-cloud.yml`
- งานที่ commit ไฟล์ใน `site/` เอง (`holidays`, `dividends`, `master`, `fs-check`, `fs-mirror`) สั่ง `deploy-ui.yml` ต่อท้ายทุกตัว
- `update-cloud.yml` ใช้หน้าเว็บจาก `main` ล่าสุดตอนเผยแพร่ กันหน้าเว็บเก่าทับงานใหม่
- `__BUILD__` ใน `index.html` ถูกแทนด้วยเลขเวอร์ชันตอน deploy ห้ามแก้ทิ้ง
- งานตั้งเวลาที่ commit เองใช้ `git pull --rebase -X theirs`: ถ้าไฟล์ชนกับรอบอื่น ใช้ของรอบล่าสุด push ไม่ได้ต้องจบด้วย error

## แก้แล้วไม่ขึ้นเว็บ
1. ดูแท็บ Actions ว่า `deploy-ui` สำเร็จไหม ถ้าขึ้นว่าดึงข้อมูลจากเว็บไม่ครบ ให้กดรันซ้ำ
2. เปิด `version.txt` บนเว็บ เทียบกับ run id ล่าสุด
3. ถ้า workflow เป็นคน commit ไฟล์: GitHub ไม่เรียก `deploy-ui` ให้เองเมื่อ push ด้วย token ของ workflow ต้องสั่ง `gh workflow run deploy-ui.yml`
