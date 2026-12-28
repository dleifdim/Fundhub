# ภาพรวมระบบ

```
SEC Open API ──> fetch_all_funds.py ──> site/data/ ─────┐
ประกาศ บลจ. ──> build_holidays.py ──> site/holidays/ ───┤
Factsheet/ETF ─> build_master.py ───> site/master/ ─────┼─> site/index.html ─> GitHub Pages
ลิงก์ บลจ. ────> tools/*fslinks*.py ─> site/fs*.json ───┤
news/ (แผนกข่าว) ─> tools/news_build.py ─> site/news/ ──┘
```

ไม่มีเซิร์ฟเวอร์และไม่มีฐานข้อมูล ทุกอย่างเป็นไฟล์นิ่ง สร้างด้วย GitHub Actions

## ไฟล์หลัก
| ไฟล์ | หน้าที่ |
|---|---|
| `site/index.html` | เว็บทั้งเว็บ (HTML, CSS, JS ในไฟล์เดียว ราว 3,700 บรรทัด) |
| `fetch_all_funds.py` | ดึงข้อมูล ก.ล.ต., จัดประเภท, กรอง NAV, เขียน `site/data/` |
| `build_holidays.py` | วันหยุดซื้อขายรายกอง |
| `build_master.py`, `master_factsheet.py` | พอร์ตของกองทุนหลัก |
| `news/` | ต้นฉบับข่าวรายวัน |
| `tools/` | ลิงก์ factsheet, ตรวจสุขภาพ, เทียบข้อมูล |
| `.github/workflows/` | งานตั้งเวลาและการเผยแพร่ |
| `reports/` | รายงานของทีม agent แต่ละแผนก |
| `CLAUDE.md` | กติกาให้ AI ใช้วิกิ และวิธีเช็กอินสถานะของทีม agent |
| `wiki/` | วิกินี้ |

`site/data/` ไม่อยู่ใน git (ดู `.gitignore`) ชุดจริงอยู่บนเว็บและใน actions cache

ต่อ: [data-pipeline](data-pipeline.md) · [website](website.md) · [deploy](deploy.md)
