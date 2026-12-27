# การเผยแพร่

| แก้อะไร | เกิดอะไรขึ้นหลัง push เข้า main |
|---|---|
| ไฟล์ใน `site/` | `deploy-ui.yml` ขึ้นเว็บเลย ใช้ข้อมูลชุดเดิมบนเว็บ |
| `fetch_all_funds.py`, `master_isin_manual.csv` | `update-cloud.yml` ดึงข้อมูลรอบใหม่ แล้วขึ้นเว็บ |
| `build_master.py`, `master_factsheet.py` | `master.yml` |
| `build_holidays.py`, `tools/build_fslinks.py` | `holidays.yml` |
| `README.md`, `reports/`, `wiki/` | ไม่ขึ้นเว็บ |

## กลไกสำคัญ
- `deploy-ui.yml` คัดลอก `data/` จากเว็บที่ใช้อยู่ เพราะข้อมูลไม่อยู่ใน git
- `update-cloud.yml` ใช้หน้าเว็บจาก `main` ล่าสุดตอนเผยแพร่ กันหน้าเว็บเก่าทับงานใหม่
- `__BUILD__` ใน `index.html` ถูกแทนด้วยเลขเวอร์ชันตอน deploy ห้ามแก้ทิ้ง

## แก้แล้วไม่ขึ้นเว็บ
1. ดูแท็บ Actions ว่า `deploy-ui` สำเร็จไหม
2. เปิด `version.txt` บนเว็บ เทียบกับ run id ล่าสุด
3. ถ้า workflow เป็นคน commit ไฟล์: GitHub ไม่เรียก `deploy-ui` ให้เองเมื่อ push ด้วย token ของ workflow ต้องสั่ง `gh workflow run deploy-ui.yml`
