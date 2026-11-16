# Group 4 Data Integration

โปรเจกต์บูรณาการข้อมูลสำหรับเลือกทำเลห้องเช่าที่เหมาะสมกับ
ร้านสินค้านำเข้าและอาหารพรีเมียมในจังหวัดอุบลราชธานี

## เป้าหมายของโครงการ

จัดอันดับห้องเช่า 7 แห่งจากจำนวนลูกค้าเป้าหมายภายในรัศมี 2 กิโลเมตร
โดยคำนวณจาก:

1. จำนวนพนักงานที่มีเงินเดือนตั้งแต่ 35,000 บาท
   และสถานที่ทำงานอยู่ภายในรัศมี 2 กิโลเมตร
2. จำนวนประชากรของหมู่บ้านที่มีรายได้เฉลี่ยต่อคนตั้งแต่
   100,000 บาทต่อปี และอยู่ภายในรัศมี 2 กิโลเมตร

ใช้ข้อมูลหมู่บ้านปี 2568 เป็นหลัก และใช้ปี 2567 เป็นข้อมูลสำรอง
เมื่อไม่มีข้อมูลปี 2568

## เทคโนโลยี

- Django: Backend และ web application
- Tailwind CSS: การออกแบบหน้าเว็บ
- `uv`: จัดการ Python environment และ dependencies
- `httpx`: เรียก external APIs
- Pydantic: ตรวจสอบและ normalize ข้อมูล

## สถาปัตยกรรม

ใช้ Django project เดียวและแยก app ตามความรับผิดชอบของแต่ละ service

```text
group4/
├─ manage.py
├─ config/                  # settings และ URL หลัก
├─ core/                    # shared infrastructure
│  ├─ http_client.py        # shared HTTP client สำหรับทุก app
│  ├─ exceptions.py         # exception กลาง
│  └─ schemas/              # Pydantic schemas
├─ apps/
│  ├─ realestate/           # ประกาศห้องเช่า
│  ├─ labor/                # ข้อมูลแรงงาน
│  ├─ villages/             # ข้อมูลหมู่บ้าน
│  └─ integration/          # รวมข้อมูลและจัดอันดับ
├─ templates/               # shared templates
├─ static/                  # Tailwind CSS และ static assets
├─ pyproject.toml
├─ uv.lock
├─ plan.md
└─ AGENTS.md
```

### Data flow

```text
External service
  → httpx ผ่าน core/http_client.py
  → app parser
  → Pydantic schema
  → normalized data
  → integration
  → Django template
```

ทุก app ต้องใช้ shared HTTP client และไม่เรียก `httpx` ซ้ำโดยตรง
การเรียก API ต้องมี timeout ตรวจสอบ status code และจัดการ error อย่างชัดเจน

## หน้าหลักที่วางแผนไว้

```text
/                         ภาพรวมและคำอธิบายโจทย์
/services/realestate/     ข้อมูลประกาศห้องเช่า
/services/labor/          ข้อมูลแรงงาน
/services/villages/       ข้อมูลหมู่บ้าน
/services/<service>/      ข้อมูล service อื่น
/integration/             รายละเอียดการรวมข้อมูล
/result/                  ตารางจัดอันดับและห้องที่เลือก
```

หน้าเว็บจะใช้ dashboard layout ที่มี sidebar สำหรับเลือก service
และเปิดดูผลการวิเคราะห์ได้จากเมนูเดียวกัน

## การติดตั้งและเริ่มต้นใช้งาน

ส่วนนี้เป็นคำสั่งเป้าหมายของโปรเจกต์ เมื่อ Django project ถูกสร้างแล้ว

ติดตั้ง dependencies:

```powershell
uv sync
```

สร้างไฟล์ environment จากตัวอย่าง:

```powershell
Copy-Item .env.example .env
```

กำหนด URL และ credential ของแต่ละ service ใน `.env`
ห้าม commit ค่า API key, password หรือ token จริงลง repository

รัน Django:

```powershell
uv run python manage.py runserver
```

## การพัฒนา

ก่อนเริ่มงานใหม่:

1. สร้างหรือ checkout branch `develop`
2. สร้าง branch แยกสำหรับฟีเจอร์
3. พัฒนาฟีเจอร์และเพิ่มการทดสอบที่เกี่ยวข้อง
4. เปิด Pull Request ไปยัง `develop`
5. ให้เพื่อนร่วมทีม review
6. แก้ไขตามข้อเสนอแนะและรัน tests อีกครั้งก่อน merge

ห้ามพัฒนาฟีเจอร์ใหม่บน branch หลักโดยตรง และห้าม merge PR
ของตนเองโดยไม่มีการ review

## ขอบเขตการส่งมอบ

- ตารางจัดอันดับห้องเช่าทั้ง 7 ห้อง
- ค่าลูกค้าเป้าหมายและห้องที่ได้รับเลือก
- แผนผังการเชื่อมข้อมูล
- โค้ดดึงและรวมข้อมูลจาก service
- กราฟสำรวจข้อมูลอย่างน้อย 3 ภาพ
- รายงานปัญหาคุณภาพข้อมูลและวิธีจัดการ

ดูรายละเอียดแผนงานได้ที่ [plan.md](./plan.md)