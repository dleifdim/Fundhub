# Fund Hub Agent Team — รายงานของแต่ละแผนก

แต่ละแผนกเป็นงานตั้งเวลา (scheduled task) ของ Claude ที่เขียนรายงานลงโฟลเดอร์นี้

| แผนก | ชื่อ | เวลา (ไทย) | ไฟล์ |
|---|---|---|---|
| ตรวจข้อมูล | Data Integrity Desk | จ.–ศ. 08:16 | `reports/data/YYYY-MM-DD.md` |
| ข่าวและคอนเทนต์ | News & Content Desk (หาและเขียนข่าว) | จ.–ศ. 07:23 และรอบเช็กข่าวใหม่ 12:43, 17:43 | `reports/news/YYYY-MM-DD.md` |
| หัวหน้า | Chief of Staff | จ.–ศ. 09:34 | `reports/chief/YYYY-MM-DD.md` |
| เทคนิค / QA เว็บ | Web QA Team | ส. 10:43 | `reports/qa/YYYY-MM-DD.md` |
| กำกับดูแล | Compliance Office | พ. 14:07 | `reports/compliance/YYYY-MM-DD.md` |
| ผลิตภัณฑ์ | Product Studio | ศ. 15:26 | `reports/product/YYYY-MM-DD.md` |

ทุกแผนกเขียนสำเนาล่าสุดไว้ที่ `reports/latest/<แผนก>.md` ด้วย หัวหน้าอ่านจากที่นั้น

รูปแบบรายงาน: สถานะ (🟢 ปกติ / 🟡 มีเรื่องรอได้ / 🔴 ด่วน) · สิ่งที่ตรวจ · ปัญหาที่พบ · แก้ไขแล้ว (พร้อม commit) · รอการตัดสินใจของเจ้าของ
