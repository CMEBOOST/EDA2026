# Group 4 Data Integration — Atlas Location Intelligence

โปรเจกต์บูรณาการข้อมูลเชิงพื้นที่ (Location Intelligence) สำหรับคัดเลือกทำเลห้องเช่าที่เหมาะสมที่สุดสำหรับ **ร้านสินค้านำเข้าและอาหารพรีเมียม ในจังหวัดอุบลราชธานี**

---

## 🎯 1. เป้าหมายของโครงการและเกณฑ์ตัดสิน

คัดเลือกและจัดอันดับห้องเช่าทั้ง **7 แห่ง** จากจำนวนลูกค้าเป้าหมายภายใน **รัศมี 2 กิโลเมตร** โดยคำนวณจาก:

$$\text{ลูกค้าเป้าหมาย (คน)} = \text{แรงงานเงินเดือน } \ge 35,000 \text{ บ.} + \text{ประชากร จปฐ. รายได้เฉลี่ย } \ge 100,000 \text{ บ./ปี}$$

1. **ฝั่งคนทำงาน (Labor API):**
   - นับพนักงานที่มีเงินเดือนตั้งแต่ **35,000 บาทขึ้นไป**
   - สถานที่ทำงาน (พิกัดบริษัท) อยู่ใน **รัศมี 2 กิโลเมตร** จากห้องเช่า
   - ข้อมูลเป็นกลุ่มตัวอย่าง **ต้องนำค่า `sample_weight` มาถ่วงน้ำหนัก** เพื่อประมาณการประชากรจริง
2. **ฝั่งผู้อยู่อาศัย (Villages Data):**
   - ประชากรของหมู่บ้านที่มีรายได้เฉลี่ยต่อคนตั้งแต่ **100,000 บาทต่อปีขึ้นไป**
   - พิกัดหมู่บ้านอยู่ใน **รัศมี 2 กิโลเมตร** จากห้องเช่า
   - ใช้ข้อมูล จปฐ. **ปี 2568 เป็นหลัก** และใช้ **ปี 2567 เป็นข้อมูลสำรอง** เมื่อไม่มีข้อมูลปี 2568
3. **การตัดสิน:** คัดเลือกห้องเช่าที่มีค่าลูกค้าเป้าหมายรวม **สูงสุด**

ตัวเลขและลำดับข้างต้นเป็น **baseline ตามโจทย์เท่านั้น**; หน้า Integration แสดงหลักฐานธุรกิจแยกต่างหากและไม่คำนวณคะแนนรวมเพื่อจัดอันดับเชิงธุรกิจ

---

## 📊 2. สถานะความคืบหน้าของโปรเจกต์ (Current Progress Roadmap)

| Service / App | หน้าที่และบทบาทในโจทย์ | สถานะ | หมายเหตุสำคัญ |
| :--- | :--- | :---: | :--- |
| **`realestate`** | ดึงข้อมูลห้องเช่า 7 แห่ง, สเปก, พิกัด | ✅ เสร็จแล้ว | Scrape HTML (`http_client` + `parsers.py`) + Pydantic Schemas + Relational DB Fallback (`RealEstateListing`) + Overview & Mini Maps |
| **`labor`** | ข้อมูลนายจ้าง, ลูกจ้างตัวอย่าง, พิกัดบริษัท | ✅ เสร็จแล้ว | Auto-pagination + Pydantic Schemas + Relational DB Fallback (`LaborCompany` / `LaborWorker`) + Residence Heatmap |
| **`villages`** | ข้อมูล จปฐ. รายได้และประชากรหมู่บ้าน | ✅ เสร็จแล้ว | อ่าน `.xlsx` ใน Memory (`openpyxl`) + Fallback ปี 68→67 + รายงาน Data Quality + Relational DB Fallback + กราฟ EDA & แผนที่ Leaflet |
| **`integration`** | เปรียบเทียบ baseline 7 ห้องและหลักฐานธุรกิจแยกตามทำเล | ✅ ใช้งานได้ | อ่านข้อมูลที่ sync ลงฐานข้อมูลเท่านั้น; แสดง source status, freshness, ข้อจำกัด และข้อมูลที่ถูกซ่อน โดยไม่มีคะแนนรวม |
| **`pos`** | ข้อมูลขายหน้าร้าน จ.อุบลฯ (สาขา `S3401`, สินค้า, สมาชิก, ใบเสร็จ) | ✅ เสร็จแล้ว | Cursor Pagination + Relational DB + กราฟวิเคราะห์กำลังซื้อ 4 มุมมอง & ตาราง Gross Margin |
| **`weather`** | อากาศรายวันปี 2025 ของ 4 สถานี จ.อุบลฯ (อุณหภูมิ, ฝน, PM2.5) | ✅ เสร็จแล้ว | แบ่งดึงทีละเดือน (≤ 31 วัน/request) + แปลง `-999` → `None` + แผนที่ 4 สถานี + กราฟ EDA 4 มุมมอง & รายงาน Data Quality |
| **`traffic`** | ปริมาณจราจรรายชั่วโมงปี 2025 บน ถ.มิตรภาพ จ.อุบลฯ (2 ทิศทาง) | ✅ เสร็จแล้ว | OAuth2 Bearer Auto-Refresh + GeoJSON `[lon, lat]` + แปลง `period_end` ข้ามเที่ยงคืน + แผนที่ & กราฟ EDA 4 มุมมอง |
| **`telco`** | ความหนาแน่นผู้ใช้งานเสาสัญญาณมือถือรายชั่วโมงปี 2025 จ.อุบลฯ (4 เสา `CT34xxxx`) | ✅ เสร็จแล้ว | ดึงไฟล์ `.jsonl.gz` 366 วัน (UTC→`+07:00`) + Retry 503 + แยกนับค่าปิดบัง `null` (726 ชม.) + แผนที่ & กราฟ EDA 4 มุมมอง |
| **`registry`** | ทะเบียนพาณิชย์ จ.อุบลฯ (22 กิจการ รวมสาขา `00082` ของ POS `S3401`) และปฏิทินวันหยุด/แคมเปญปี 2025 (26 รายการ) | ✅ เสร็จแล้ว | ถอดรหัส `TIS-620 (cp874)` + แปลงวันที่ พ.ศ. + Fallback `/api/search` JSON คีย์ไทย + แยกวันหยุดราชการ 22 วันจากแคมเปญ `11.11`/`12.12` |
| **`hospital`** | โรงพยาบาลและบริการสุขภาพ FHIR R4 จ.อุบลฯ (3 แห่ง, 1,057 คนไม่ซ้ำ, 2,103 Encounter ปี 2025) | ✅ เสร็จแล้ว | ตามลิงก์ `next` + SSRF/Loop Guard + Normalize ICD-10 (20→12 โรค) + รวมคนซ้ำ `person_key` + Aggregate Privacy Mode |
| **`fire`** | สถานีดับเพลิงและเหตุเพลิงไหม้ Legacy XML จ.อุบลฯ ปี พ.ศ. 2568 (2 สถานี, 125 รายงาน → 122 เหตุจริง) | ✅ เสร็จแล้ว | Safe XML Parser + แก้พิกัดสลับแกน (`#5360`) + จัดคลัสเตอร์เหตุแจ้งซ้ำ 3 คู่ไม่ให้เบิ้ลยอดเสียหาย/เสียชีวิต + แผนที่ Esri |
| **`services เสริมอื่น`** | `exports` ฯลฯ | ⚪ บริบทเสริม | สำหรับแสดงข้อมูลบริบทเพิ่มเติมใน Dashboard |

---

## 🏗️ 3. สถาปัตยกรรมและโครงสร้างไฟล์ (Project Architecture)

ใช้ Django project เดียวและแยก Django app ตามความรับผิดชอบของแต่ละ Service:

```text
group4/
├─ manage.py
├─ config/                  # Settings และ URL Routing หลักของ Django
├─ core/                    # Shared Infrastructure กลาง (ห้ามแก้ไขโดยพลการ)
│  ├─ http_client.py        # Shared HTTP Client กลางสำหรับทุก App
│  ├─ schemas.py            # Pydantic Schemas กลางสำหรับ Validate ข้อมูล
│  └─ settings.py           # Pydantic Settings โหลดคอนฟิกจาก .env
├─ apps/
│  ├─ realestate/           # จัดการข้อมูลห้องเช่า 7 แห่ง (services.py, parsers.py, models.py)
│  ├─ labor/                # จัดการข้อมูลแรงงานและนายจ้าง (services.py, models.py)
│  ├─ villages/             # จัดการข้อมูลหมู่บ้าน จปฐ. (services.py, parsers.py, models.py)
│  ├─ pos/                  # จัดการข้อมูลขายหน้าร้าน จ.อุบลฯ (services.py, models.py)
│  ├─ weather/              # จัดการข้อมูลอากาศรายวัน 4 สถานี จ.อุบลฯ (services.py, parsers.py, models.py)
│  ├─ traffic/              # จัดการข้อมูลจราจรรายชั่วโมง OAuth2 + GeoJSON (services.py, parsers.py, models.py)
│  ├─ telco/                # จัดการข้อมูลเสาสัญญาณมือถือ .jsonl.gz + Retry 503 (services.py, parsers.py, models.py)
│  ├─ registry/             # จัดการทะเบียนพาณิชย์ TIS-620/cp874 + วันหยุดปี 2025 (services.py, parsers.py, models.py)
│  ├─ hospital/             # จัดการข้อมูลโรงพยาบาลและผู้รับบริการ FHIR R4 (services.py, parsers.py, models.py)
│  ├─ fire/                 # จัดการข้อมูลสถานีดับเพลิงและเหตุเพลิงไหม้ Legacy XML พ.ศ. 2568 (services.py, parsers.py, models.py)
│  └─ integration/          # โหลด snapshot แบบอ่านอย่างเดียวและประกอบรายงานทำเลสอง track
├─ templates/               # Shared HTML Templates (Tailwind CSS)
│  ├─ base.html             # Layout หลัก (Sidebar + Header)
│  ├─ realestate/           # หน้าเว็บห้องเช่า
│  ├─ labor/                # หน้าเว็บแรงงาน
│  ├─ villages/             # หน้าเว็บข้อมูลหมู่บ้าน จปฐ. (กราฟ EDA + แผนที่ + ตาราง)
│  ├─ pos/                  # หน้าเว็บวิเคราะห์กำลังซื้อหน้าร้าน POS จ.อุบลฯ
│  ├─ weather/              # หน้าเว็บวิเคราะห์สภาพอากาศ ปริมาณฝน และฝุ่น PM2.5 จ.อุบลฯ
│  ├─ traffic/              # หน้าเว็บวิเคราะห์ปริมาณจราจร ชั่วโมงเร่งด่วน และสัดส่วนประเภทรถ จ.อุบลฯ
│  ├─ telco/                # หน้าเว็บวิเคราะห์ความหนาแน่นผู้ใช้งานเสาสัญญาณมือถือ จ.อุบลฯ
│  ├─ registry/             # หน้าเว็บระบบนิเวศทะเบียนพาณิชย์ จ.อุบลฯ และปฏิทินวันหยุด/แคมเปญปี 2025
│  ├─ hospital/             # หน้าเว็บวิเคราะห์บริการสุขภาพ สิทธิการรักษา และกลุ่มโรค ICD-10 จ.อุบลฯ
│  └─ fire/                 # หน้าเว็บวิเคราะห์สถิติอัคคีภัย ความปลอดภัยอาคาร และสถานีดับเพลิง จ.อุบลฯ
├─ theme/                   # Tailwind CSS Theme Application
├─ pyproject.toml           # การจัดการ Dependencies ด้วย uv
├─ uv.lock
├─ .env.example
├─ AGENTS.md                # กฎและข้อตกลงการพัฒนาของทีม
└─ README.md
```

### Data Flow มาตรฐาน
```text
External API / Web
  → App Service & Parser (apps/<service>/services.py, parsers.py) ผ่าน core/http_client.py
  → Validate ผ่าน Pydantic Schema (core/schemas.py)
  → ซิงค์ลง SQLite (models.py) และ Django Cache (django.core.cache)

SQLite records + sync metadata
  → apps/integration โหลด snapshot แบบอ่านอย่างเดียว (ไม่เรียก external API)
  → คำนวณ baseline และ business evidence แยกกัน
  → แสดงแหล่งข้อมูล เวลาซิงค์ ช่วงข้อมูล คุณภาพ และข้อจำกัดบน Django Template
```

---

## 📐 4. มาตรฐานการเขียนโค้ดร่วมกัน (Team Coding Standards)

เพื่อให้การทำงานร่วมกันเป็นระเบียบและโค้ดไม่ตีกัน สมาชิกทุกคนต้องปฏิบัติตามมาตรฐานนี้:

1. **Shared HTTP Client (`core/http_client.py`)**:
   - ทุก App **ต้องเรียก external API ผ่าน `http_client` ตัวกลางเท่านั้น** (ห้าม `import httpx` แยกยิงตรงเอง)
   - ตัวอย่างการใช้งาน:
     ```python
     from core.http_client import http_client
     response = http_client.get(url, params=params, auth=auth)
     ```
2. **Pydantic Validation (`core/schemas.py`)**:
   - ทุก Service ต้องกำหนด Schema เพื่อ Validate Type และช่วงพิกัดให้เป็นตัวเลขที่ถูกต้องก่อนส่งต่อ
3. **Caching & Data Source Badge (`data_from`)**:
   - ทุก Service ต้องมีระบบแคช และตั้งชื่อ `cache_key` ให้สอดคล้องกับพารามิเตอร์ของแต่ละ Service (เนื่องจากไม่ใช่ทุก Service จะมี `offset`/`limit` เช่น บาง Service อาจแบ่งหน้าด้วย `page`, ข้อมูล จปฐ. อาจแบ่งตาม `year`, หรือหากเป็นข้อมูลชุดเดียวคงที่ สามารถใช้ชื่อ Service และ Version ได้โดยตรง เช่น `realestate:listings:v2`) เพื่อป้องกันไม่ให้ข้อมูลแคชทับซ้อนกัน
   - Function ใน `services.py` ต้องคืนค่าสถานะ `data_from` (`"api"`, `"cache"`, `"database"`) ออกมาด้วยเสมอ
   - หน้าบ้าน (Template) ต้องแสดงป้าย Badge บอกแหล่งที่มาของข้อมูล (สดจาก API / แคช / สำรองจากฐานข้อมูล) เพื่อความโปร่งใสของคุณภาพข้อมูล
4. **UI & Templates**:
   - ใช้ Tailwind CSS และสืบทอดจาก `templates/base.html`

---

## 🗺️ 5. แผนผังเส้นทาง URL (Routing Map)

| Path | หน้าเว็บ | ฟังก์ชันการทำงาน |
| :--- | :--- | :--- |
| `/` | **ประกาศห้องเช่า (Real Estate)** | รายละเอียดโจทย์กลุ่ม 4, สเปกห้องเช่า 7 แห่ง, แผนที่ Leaflet |
| `/labor/` | **ข้อมูลแรงงาน (Labor)** | สถานประกอบการ 16 แห่ง, Heatmap ที่พักอาศัยคนเงินเดือน $\ge 35k$ |
| `/villages/` | **ข้อมูลหมู่บ้าน (Villages)** | ข้อมูล จปฐ. จ.อุบลราชธานี (ปี 68 สำรอง 67), รายงาน Data Quality, กราฟ EDA 2 ภาพ, แผนที่ Leaflet และตารางจัดเรียง (รองรับ `?refresh=1`) |
| `/pos/` | **ระบบขายหน้าร้าน (POS Insights)** | ยอดขายสาขา `S3401` ปี 2025, พฤติกรรมการช้อปปิ้งรายชั่วโมง, กำลังซื้อตามระดับสมาชิก/`village_code` และตาราง Gross Margin สินค้า |
| `/weather/` | **สภาพอากาศและฝุ่น PM2.5 (Weather)** | สถานีตรวจอากาศ 4 แห่งใน จ.อุบลฯ ปี 2025, แผนที่ Leaflet, กราฟฤดูกาล/ฝน/PM2.5 4 มุมมอง, รายงาน Data Quality (`-999` & วันขาดหาย) และตารางรายวัน |
| `/traffic/` | **ปริมาณจราจร (Traffic)** | จุดตรวจวัด 2 ทิศทางบน ถ.มิตรภาพ ปี 2025 (`17,431` ชม.), แผนที่ Leaflet, กราฟชั่วโมงเร่งด่วน/วันในสัปดาห์/สัดส่วนประเภทรถ และตารางสรุปรายวัน |
| `/telco/` | **ความหนาแน่นมือถือ (Telco)** | เสาสัญญาณ `CT34xxxx` 4 ต้นรอบโซนห้องเช่า ปี 2025 (`35,040` ชม.), แผนที่ `4G`/`5G`, กราฟความหนาแน่นผู้คนรายชั่วโมง/รายเสา และรายงานค่าที่ถูกปิดบัง (`null`) |
| `/registry/` | **ทะเบียนพาณิชย์และวันหยุด (Registry)** | ร้านค้าในทะเบียนพาณิชย์ จ.อุบลฯ 22 แห่ง (`TIS-620/cp874`, พิกัดห้างสาขา `00082`), แผนที่ Leaflet, กราฟ EDA 4 มุมมอง และปฏิทินวันหยุด/แคมเปญปี 2025 |
| `/hospital/` | **โรงพยาบาลและการรับบริการ (Hospital)** | โรงพยาบาล จ.อุบลฯ 3 แห่ง (`977` เตียง), สถิติผู้ป่วยไม่ซ้ำ `1,057` คน, การมารับบริการปี 2025 `2,103` ครั้ง, กราฟกลุ่มโรค ICD-10 / สิทธิการรักษา (ปราศจาก PII) |
| `/fire/` | **อัคคีภัยและสถานีดับเพลิง (Fire)** | สถานีดับเพลิง จ.อุบลฯ 2 แห่ง (`10` คัน), เหตุเพลิงไหม้จริงปี พ.ศ. 2568 จำนวน `122` เหตุ (ยุบจาก `125` รายงาน XML), แผนที่ Esri และกราฟฤดูกาลเผาในที่โล่ง/ความปลอดภัยอาคาร |
| `/integration/` | **วิเคราะห์ทำเล (Integration)** | แผนที่ Leaflet รวมตำแหน่งจากบริการที่มีพิกัด พร้อมตัวกรองแยก Service, baseline ตามโจทย์ และหลักฐานธุรกิจแยกตามห้องเช่าทั้ง 7 แห่ง |
| `/admin/` | **Django Admin** | ระบบจัดการฐานข้อมูลหลังบ้าน |

---

### ขอบเขตของรายงาน Integration

- **Baseline:** Haversine ภายใน 2 กม.; ใช้พิกัดสถานที่ทำงานของบริษัทและ `monthly_salary >= 35,000` พร้อมรวม `sample_weight`; รวมประชากรหมู่บ้านรายได้เฉลี่ยต่อคน `>= 100,000` บาท/ปี โดยคงกฎเลือกข้อมูลปี 2568 และ fallback ปี 2567 ที่มีอยู่
- **หลักฐานธุรกิจ:** แสดง POS ที่สังเกตจากสาขาที่มีอยู่, สถิติสมาชิก POS แบบรวมที่ไม่แยกตามหมู่บ้าน, ทะเบียนกิจการใกล้ทำเล, คุณสมบัติพื้นที่, traffic/telco, สภาพอากาศ, เหตุเพลิงไหม้ และบริบทสถานพยาบาลระดับองค์กร แยกเป็นรายทำเล ไม่รวมเป็นคะแนนเดียว
- **การเชื่อมเวลา:** ใช้เวลาไทย (`Asia/Bangkok`) สำหรับการสรุป POS, traffic, telco และการเทียบวันหยุด; Traffic/Telco แสดงจำนวน readings ช่วงวันที่ครอบคลุม และสรุปตามชั่วโมงของวัน โดยไม่แสดง metric แยกทีละวัน ข้อมูลย้อนหลังไม่ใช่หลักฐานเชิงเหตุและผลหรือจำนวนคนเดินผ่านหน้าร้าน
- **ความสดของข้อมูล:** หลักฐานประกอบส่วนใหญ่เป็นข้อมูลปี 2025 จึงเป็นบริบทย้อนหลัง ไม่ใช่อุปสงค์ปัจจุบันในปี 2026
- **แผนที่:** ใช้ล้อเมาส์เพื่อซูมและแผงตัวกรองแบบ responsive เพื่อเลือก Service และดูจำนวนหมุด พร้อมเปิด/ปิดวงรัศมี 2 กม. รอบห้องเช่า; วงระยะเป็นภาพอ้างอิง ไม่กรองหมุด และไม่ปักหมุด POS จนกว่าจะมีพิกัดที่ยืนยันได้
- **ข้อจำกัดและความเป็นส่วนตัว:** POS มีสาขาเดียวและไม่มีความสัมพันธ์ระดับรายการสินค้าในใบเสร็จ; ไม่มีการแสดงรหัสหรือจำนวนสมาชิก POS แยกตามหมู่บ้าน และกลุ่มสมาชิกที่มีน้อยกว่า 10 รายถูกซ่อน; sensor/tower และสถานีอากาศเป็น proxy; mapping TSIC/คำอธิบายเป็นข้อเสนอให้ตรวจทาน; ข้อมูลผู้ป่วยและ Encounter ไม่ถูกโหลดหรือใช้ในรายงาน
- หน้ารายงานไม่ยิง API และไม่เติมค่าที่ขาดให้เป็นศูนย์ แหล่งข้อมูลที่ไม่มีหรือ sync ไม่ครบจะแสดงสถานะและคำเตือนตาม snapshot

## 🚀 6. การติดตั้งและเริ่มต้นใช้งาน (Getting Started)

### ความต้องการพื้นฐาน
- Python >= 3.13
- [`uv`](https://github.com/astral-sh/uv) (เครื่องมือจัดการ Environment และ Package)

### ขั้นตอนติดตั้ง
1. Clone repository:
   ```powershell
   git clone <repo-url>
   cd EDA2026
   ```
2. ติดตั้ง Dependencies ทั้งหมดผ่าน `uv`:
   ```powershell
   uv sync
   ```
3. คัดลอกและตั้งค่า Environment Variables:
   ```powershell
   Copy-Item .env.example .env
   ```
   *กรอก `X_API_Key` และ `client_secret` ของคุณลงในไฟล์ `.env`*

4. รัน Database Migration:
   ```powershell
   uv run python manage.py migrate
   ```
5. รันเซิร์ฟเวอร์สำหรับพัฒนา:
   ```powershell
   uv run python manage.py runserver
   ```
   *เปิดเบราว์เซอร์ไปที่ `http://127.0.0.1:8000/`*

6. (กรณีแก้ไขไฟล์ CSS/Tailwind) คอมไพล์ CSS หรือรัน Watcher:
   ```powershell
   # คอมไพล์ครั้งเดียว
   uv run python manage.py tailwind build

   # หรือเปิดโหมดเฝ้าดูการเปลี่ยนแปลงอัตโนมัติระหว่างพัฒนา
   uv run python manage.py tailwind start
   ```

7. รันชุดทดสอบระบบ (Unit Tests):
   ```powershell
   uv run python manage.py test apps.villages.tests apps.labor.tests apps.realestate.tests apps.pos.tests apps.weather.tests apps.traffic.tests apps.telco.tests apps.registry.tests apps.hospital.tests apps.fire.tests
   ```

---

## 🌿 7. กฎการทำงานร่วมกันผ่าน Git (Contribution Workflow)

เนื่องจากโปรเจกต์นี้มีผู้พัฒนาหลายคน เพื่อไม่ให้โค้ดทับซ้อนกัน ขอให้ปฏิบัติตามขั้นตอนอย่างเคร่งครัด:

1. **ห้าม Commit หรือ Push โค้ดตรงเข้า Branch `main` หรือ `develop` โดยเด็ดขาด**
2. **การแตก Branch ใหม่เพื่อพัฒนาฟีเจอร์:**
   - สลับและดึงโค้ดล่าสุดจาก `develop` ก่อนเสมอ:
     ```powershell
     git checkout develop
     git pull origin develop
     ```
   - **แตก Branch ใหม่ตามรูปแบบ: `develop-[ชื่อของตัวเอง]`** เช่น:
     ```powershell
     git checkout -b develop-boost
     ```
     *(หรือกรณีทำหลาย Feature: `develop-boost-villages`, `develop-boost-integration`)*
3. **การรวมโค้ดเข้าสู่ `develop`:**
   - เมื่อพัฒนาและทดสอบเรียบร้อย ให้ Push กิ่งของตัวเองขึ้น Remote:
     ```powershell
     git push -u origin develop-boost
     ```
   - เปิด **Pull Request (PR)** จากกิ่ง `develop-[ชื่อของตัวเอง]` เข้าสู่ `develop`
4. **การปล่อยงานขึ้น `main` (Production Branch) — ต้องมีคนช่วยดูเสมอ:**
   - **ห้าม Push ตรงเข้า `main` ทุกกรณี**
   - การอัปเดตโค้ดขึ้น `main` ต้องทำผ่านการเปิด **Pull Request (PR) จาก `develop` เข้าสู่ `main` เท่านั้น**
   - **ต้องมีเพื่อนร่วมทีมช่วย Review & Approve เสมอ** พร้อมทั้งรันการทดสอบระบบ (Django Check / Test) ให้ผ่านเรียบร้อยก่อนจึงจะสามารถกด Merge เข้า `main` ได้
