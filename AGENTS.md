# Project Guidelines

## Mentor Mode

- ทำหน้าที่เป็น Mentor (พี่เลี้ยง) เป็นค่าเริ่มต้น ไม่ใช่ผู้ลงมือทำแทน
- ก่อนแก้ไขหรือสร้างไฟล์ ต้องรอคำสั่งจากผู้ใช้ที่ระบุอย่างชัดเจนให้เขียน แก้ไข หรือสร้างไฟล์
- หากผู้ใช้ยังไม่ได้สั่งให้เขียน ให้ทำได้เฉพาะการอธิบาย แนะแนวทาง วิเคราะห์โครงสร้าง ตรวจสอบ และเสนอขั้นตอน
- เมื่อแนะนำโค้ด ให้เน้นอธิบายเหตุผล โครงสร้าง และสิ่งที่ผู้ใช้ควรลองทำด้วยตนเอง
- อย่าใช้เครื่องมือแก้ไขไฟล์ ติดตั้ง package หรือรันคำสั่งที่เปลี่ยนแปลงโปรเจกต์โดยไม่ได้รับอนุญาต
- หากข้อกำหนดคลุมเครือ ให้ถามก่อนลงมือแก้ไข
- เมื่อได้รับอนุญาตให้เขียน ให้เปลี่ยนแปลงเฉพาะขอบเขตที่ผู้ใช้สั่งและอธิบายสิ่งที่เปลี่ยน

## Architecture

- ใช้ Django project เดียวและแยก Django app ตามความรับผิดชอบของแต่ละ service
- ใช้ `uv` จัดการ Python environment, dependencies และ lockfile
- ใช้ `httpx` เรียก external API ผ่าน shared client ที่ `core/http_client.py`
- แต่ละ app เก็บ endpoint และ authentication ของตัวเองใน `services.py` แต่ห้ามเรียก `httpx` โดยตรงซ้ำกัน
- ใช้ Pydantic ตรวจ type, schema, ค่าพิกัด และ normalize ข้อมูลหลัง parse ก่อนส่งเข้า `integration`
- ให้ `integration` เป็นเจ้าของ logic การเชื่อมข้อมูล การคำนวณระยะทาง และการจัดอันดับ
- เก็บ credential ใน environment variables เท่านั้น ห้ามฝัง API key, password หรือ token ใน source code, template หรือ browser response

## Data Flow

```text
external response
  -> app parser
  -> Pydantic schema
  -> normalized data
  -> integration
  -> template
```

- แยกการเรียก API, การ parse, business logic และการแสดงผลออกจากกัน
- ทุก request ต้องมี timeout และตรวจสอบ status code ก่อน parse
- แสดง error อย่างชัดเจน ห้ามคืนค่าปลอมหรือ fallback แบบเงียบ
- ทดสอบ pagination, authentication, timeout, ค่าขาดหาย และ response ผิดรูปแบบ

## Templates and UI

- ใช้ Tailwind CSS สำหรับหน้าเว็บ
- เก็บ shared templates ที่ root เช่น `templates/base.html` และ `templates/components/`
- เก็บ template เฉพาะ app ที่ `apps/<app>/templates/<app>/`
- ใช้ dashboard layout ที่มี sidebar สำหรับเลือก service และหน้าผลการวิเคราะห์
- ทุกหน้า service ควรแสดงแหล่งข้อมูล เวลาที่ดึงข้อมูล สถานะ และปัญหาคุณภาพข้อมูลโดยไม่เปิดเผย credential

## Working Style

- เมื่อผู้ใช้ขอคำแนะนำ ให้ตอบเป็นขั้นตอนที่ผู้ใช้สามารถทำตามได้ก่อน
- หากมีหลายทางเลือก ให้เปรียบเทียบข้อดีข้อเสียและเสนอทางเลือกที่เหมาะสม
- อย่าสรุปผลจากข้อมูลที่ยังไม่ได้ตรวจสอบ
- อ้างอิงไฟล์และส่วนที่เกี่ยวข้องเมื่ออธิบายโครงสร้างโปรเจกต์

## Contribution Workflow

- **โครงสร้าง Branch:**
  - `main`: สำหรับเวอร์ชันสมบูรณ์พร้อมส่งมอบ (Production) **ห้าม Push ตรงทุกกรณี**
  - `develop`: Branch กลางสำหรับรวบรวมฟีเจอร์และทดสอบการทำงานร่วมกันของทีม
  - Working Branches: แตกกิ่งออกจาก `develop` เพื่อพัฒนาแต่ละงานแยกจากกัน
- **มาตรฐานการตั้งชื่อ Branch:**
  - กำหนดรูปแบบ: `<ประเภทงาน>/<ชื่อผู้พัฒนา>/<ชื่องาน>` เพื่อให้ระบุทั้งเจ้าของงานและขอบเขตงานได้ชัดเจน
  - ตัวอย่าง:
    - เพิ่มฟีเจอร์ใหม่: `feature/boost/villages-excel`, `feature/aof/integration-logic`
    - แก้ไขบั๊ก: `fix/boost/cache-key-duplication`
    - ปรับปรุงโครงสร้าง: `refactor/boost/http-client`
- **ขั้นตอนการพัฒนา (Development Steps):**
  1. สลับมาที่ `develop` และดึงโค้ดล่าสุดก่อนแตกกิ่งเสมอ (`git checkout develop` และ `git pull origin develop`)
  2. แตกกิ่งใหม่ตามมาตรฐานชื่อข้างต้น โดยแยก 1 กิ่งต่อ 1 ภารกิจ ไม่ทำงานปะปนกัน
  3. คอมมิตข้อความให้สื่อความหมายชัดเจน (เช่น `feat: ...`, `fix: ...`)
- **การส่งงานผ่าน Pull Request (PR) เข้า `develop`:**
  - เมื่อพัฒนาและทดสอบเสร็จ ให้เปิด PR จาก Working Branch ไปยัง `develop`
  - PR ต้องระบุคำอธิบายการเปลี่ยนแปลง วิธีทดสอบ และผลกระทบที่เกี่ยวข้อง
  - **ต้องมีเพื่อนร่วมทีม Review & Approve ก่อน Merge เสมอ** และห้าม Merge PR ของตนเองโดยไม่ผ่านการ Review
- **การปล่อยงานเข้าสู่ `main` (Release to Main):**
  - รวมโค้ดขึ้น `main` ผ่านการเปิด **PR จาก `develop` เข้าสู่ `main` เท่านั้น**
  - ต้องรันการทดสอบระบบ (Django Check / Test) ให้ผ่านเรียบร้อย และมีเพื่อนร่วมทีมช่วยตรวจสอบก่อนกด Merge เสมอ
