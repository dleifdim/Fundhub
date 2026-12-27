# Log

## 2026-12-27 · เพิ่มวันหยุด KKP 92 โครงการ (`COMMITX`)
- อ่านจากปฏิทินของ บลจ. ผ่านเบราว์เซอร์ในตัวของแอป เพิ่ม `parse_kkp`, `kkp_label`, `tools/kkp_collect.js`, `manual_holidays/KKP.json`
- หน้ากองบอกเมื่อปีหน้ามีแต่วันหยุดไทย และ `health_check.py` เตือนเมื่อไฟล์ที่อ่านเองเก่าเกิน 60 วัน

## 2026-12-27 · เพิ่มวันหยุด DAOL และ Asset Plus (`59433e2`)
- ใช้หน้าปฏิทินที่เจ้าของบันทึกส่งมา และแก้ตัวอ่าน Asset Plus ที่ทำวันหยุดของ บลจ. หาย

## 2026-12-27 · ค้นวันหยุด DAOL, KKP, Asset Plus รอบสอง
- ไม่พบแหล่งที่เปิดให้ใช้และครบรายกอง ผลอยู่ใน [open-items](open-items.md)

## 2026-12-27 · เพิ่มประวัติปันผลจากเว็บ SCBAM
- เพิ่ม `tools/build_dividends.py`, `dividends.yml`, `site/dividends/amc.js` และ `addAmcDiv`, `divRoot`, `simSeries` ใน `site/index.html`
- แก้ [calculations](calculations.md), [other-data](other-data.md), [deploy](deploy.md), [decisions](decisions.md), [open-items](open-items.md)

## 2026-12-27 · วันหยุดไม่หายเมื่ออ่านบางกองไม่สำเร็จ (`09d5aa9`)
- พบว่ารอบวันหยุดรอบที่สองบันทึกไม่ได้เพราะไฟล์ชนกัน แต่ขึ้นว่าสำเร็จ แก้ใน 4 workflow
- รอบ 27 ธ.ค. อ่าน MFC ได้แล้ว และ SCBAM มีวันหยุดปี 2570 แล้ว

## 2026-12-27 · รวมปันผลในหน้าลงทุนย้อนหลัง
- เพิ่ม `divAdj`, `divState`, `divGaps`, `silentPaid` และปรับ `xdOf` ให้หาวัน XD แม่นขึ้น (มีผลกับลูกศร XD บนกราฟด้วย)
- เพิ่ม `classStart` ตัด NAV ของชนิดหน่วยอื่นที่ปนก่อนวันเปิด พบ 6 ชนิดหน่วย เช่น ES-SET50-D
- ตรวจเว็บ SCBAM และ BBLAM หาประวัติปันผล ผลอยู่ใน [open-items](open-items.md)
- แก้ [calculations](calculations.md), [nav-quality](nav-quality.md), [pitfalls](pitfalls.md), [open-items](open-items.md)

## 2026-12-27 · เอาบรรทัดผลกระทบออกจากหน้าข่าว
- ลบแถบคะแนน x/5 บนการ์ดข่าวใน `renderNews` คงบรรทัด "ผลต่อกองทุน" ไว้ และแก้ [other-data](other-data.md)

## 2026-12-27 · เลิกใช้สำเนาเว็บที่เป็น Claude artifact
- แก้ [website](website.md) และเพิ่มเหตุผลใน [decisions](decisions.md)
- เอาขั้นตอนอัปเดต artifact ออกจากคำสั่งงานตั้งเวลาทั้ง 6 แผนก
- ยังมีโค้ดรองรับ artifact ใน `saveFile` ของ `site/index.html` ไม่กระทบเว็บจริง

## 2026-12-27 · งวดของผลตอบแทนและปันผลที่ขาด (`713ed4a`)
- เพิ่ม `perfAsOf` และ `silentDrop` ใน `site/index.html`
- ปิดเรื่อง DAOL-GTECH และหาสาเหตุปันผลที่ขาดของ BCAP กับ SCB ชนิด P

## 2026-12-27 · ตรวจความพร้อมก่อนรอบจริง 28 ธ.ค.
- `update-cloud.yml`: รอบ factsheet รายสัปดาห์ไม่ผูกกับชั่วโมงแล้ว และถอยไปใช้ชุดเดิมถ้าดึงไม่สำเร็จ
- `fetch_dividends`: ดึงไม่สำเร็จให้ใช้ประวัติเดิม ไม่ใช่ค่าว่าง
- `holidays.yml`, `master.yml`: push ไม่สำเร็จให้จบด้วย error
- `CLAUDE.md`: เพิ่มวิธีใช้เครื่องของงานตั้งเวลา
- `update-cloud.yml`: เพิ่ม input `scheduled` ให้งานตั้งเวลาของ Claude สั่งรอบเช้าได้โดยยังดึง factsheet รายสัปดาห์ตามปกติ

## 2026-12-27 · แก้งานค้างเรื่องวันหยุดและการเผยแพร่ (`6e7fa07`)
- deploy หยุดเองเมื่อดึงข้อมูลไม่ครบ, `fs-check` และ `fs-mirror` สั่งขึ้นเว็บเอง, แก้คำอธิบาย `DCA_ON`
- พบสาเหตุที่วันหยุด 3 บลจ. ขาด: เว็บตอบ 403 ยังไม่มีข้อมูลเพิ่ม
- ตัวอ่าน BBLAM อ่านทุกไฟล์วันหยุดในหน้า เดิมอ่านแค่ไฟล์แรก (`441677d`)

## 2026-12-27 · ให้ AI อ่านวิกิเอง
- เพิ่มกติกาใน `CLAUDE.md` ที่รากของ repo: อ่านวิกิก่อนแก้โค้ด และอัปเดตหลังทำเสร็จ

## 2026-12-27 · ย้ายวิกิเข้า repo
- ย้ายจากคอมของเจ้าของมาไว้ที่ `wiki/` ชุดนี้เป็นชุดหลัก
- ตรวจถึง commit `0af5390`: มีแค่ `CLAUDE.md` ที่รากของ repo เพิ่มเข้ามา เพิ่มลงหน้า [overview](overview.md)

## 2026-12-27 · สร้างวิกิ
- อ่าน repo ถึง commit `76e777d` ประวัติ commit ตั้งแต่ 16 ธ.ค. 2569 และรายงาน `reports/data/2026-12-27.md`
- อ่านแบบเจาะจงเฉพาะส่วนหลัก ยังไม่ได้อ่านทุกบรรทัดของ `site/index.html`, `build_holidays.py` และ `master_factsheet.py`
- ไม่ได้ตรวจกฎภาษีกับกรมสรรพากร และไม่ได้เปิดทดสอบเว็บจริง
- พบเรื่องที่ควรตรวจ 5 ข้อ บันทึกใน [open-items](open-items.md)
