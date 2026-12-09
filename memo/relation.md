# แผนผังความสัมพันธ์และการเชื่อมโยงข้อมูล (Data Relationships & Linkage Map)

เอกสารนี้สรุปแหล่งข้อมูล ตารางในฐานข้อมูล SQLite คอลัมน์ที่ใช้เชื่อมโยง และเงื่อนไขทางธุรกิจของโปรเจกต์กลุ่ม 4 (**ร้านสินค้านำเข้าและอาหารพรีเมียม จ.อุบลราชธานี**) สำหรับใช้อ้างอิงตอนพัฒนาแอป `integration` และใช้ตอบ **สิ่งที่ต้องส่งข้อที่ 2 (แผนผังการเชื่อมข้อมูล)**

---

## 1. การแบ่งระดับการใช้ข้อมูล (2-Layer Strategy)

1. **Layer 1 — ข้อมูลหลักสำหรับสูตรตัดสิน (Core Decision Data):**
   - ใช้คำนวณค่า **`ลูกค้าเป้าหมาย (คน)`** เพื่อจัดอันดับห้องเช่าทั้ง **7 ห้อง** ตามเกณฑ์โจทย์อย่างเคร่งครัด
   - ประกอบด้วย 3 แหล่ง: **`realestate`** (พิกัดห้องเช่า) + **`labor`** (พิกัดที่ทำงาน & เงินเดือนลูกจ้าง) + **`villages`** (พิกัดหมู่บ้าน & รายได้เฉลี่ย จปฐ.)
2. **Layer 2 — ข้อมูลเชิงลึกเสริมการวิเคราะห์ธุรกิจ (Supporting Market Intelligence):**
   - **ไม่นำไปบวกปนในสูตรคะแนนหลัก** แต่ใช้อธิบายกำลังซื้อจริงในพื้นที่ พฤติกรรมการช้อปปิ้ง ช่วงเวลาเปิด-ปิดร้าน และหมวดสินค้าที่เหมาะสม
   - ประกอบด้วย: **`pos`** (เชื่อมกับหมู่บ้านผ่าน `village_code` และเชื่อมกับทะเบียนสาขาผ่าน `registry_branch_no`)
   - และ **`weather`** (เชื่อมกับ POS ผ่าน "วันที่" และเชื่อมกับห้องเช่าผ่าน "สถานีที่ใกล้ที่สุด" — ทั้งสองอย่างคำนวณใน `integration`)
   - และ **`traffic`** (เชื่อมกับ POS ผ่าน "ชั่วโมงและวันที่เริ่มนับ `period_start` (+07:00)" และเชื่อมกับห้องเช่าทั้ง 7 แห่งผ่านระยะทาง Haversine ไปยังจุดตรวจวัดบน ถ.มิตรภาพ — คำนวณใน `integration`)
   - และ **`telco`** (เชื่อมความหนาแน่นผู้ใช้งานมือถือรายชั่วโมง `hour_start` (`+07:00`) กับชั่วโมงของ `POS`/`Traffic` และเชื่อมเสาสัญญาณ `CT34xxxx` ทั้ง 4 ต้นกับห้องเช่าทั้ง 7 แห่งผ่านระยะทาง Haversine — คำนวณใน `integration`)
   - และ **`registry`** (ทะเบียนพาณิชย์ จ.อุบลฯ `TIS-620/cp874` เชื่อม `branch_no = "00082"` กับ `PosStore.registry_branch_no` เพื่อระบุพิกัดจริงของห้าง `S3401`, วิเคราะห์ระบบนิเวศร้านค้าที่ยังเปิดอยู่รอบห้องเช่า 2.0 กม. และเชื่อมปฏิทิน `RegistryHoliday` ปี 2025 กับ `POS`/`Traffic`/`Telco`)
   - และ **`hospital`** (ข้อมูลโรงพยาบาลและบริการสุขภาพ FHIR R4 จ.อุบลฯ 3 แห่ง เชื่อม `HospitalPatient.village_code` กับ `Village.village_code` เพื่อดูสัดส่วนสิทธิข้าราชการ/ประกันสังคมและภาระโรค NCDs/ทางเดินหายใจ และเชื่อมเวลา `start_time (+07:00)` รายวันกับ `WeatherDaily.pm25_ugm3`)
   - และ **`fire`** (สถานีดับเพลิง 2 แห่งและบันทึกเหตุเพลิงไหม้ Legacy XML ปี พ.ศ. 2568 จ.อุบลฯ 122 เหตุการณ์จริง เชื่อมเชิงพื้นที่กับห้องเช่าทั้ง 7 แห่งเพื่อประเมินความเสี่ยงอัคคีภัยอาคารพาณิชย์ และเชื่อมเชิงเวลากับ `WeatherDaily.pm25_ugm3` & `HospitalEncounter` โรคทางเดินหายใจ `J069`)

---

## 2. แผนผังความสัมพันธ์ของตารางทั้งหมด (ER & Spatial Linkage Diagram)

```mermaid
flowchart TB
    subgraph CORE["Layer 1: ข้อมูลหลักคำนวณคะแนนตัดสิน (รัศมี ≤ 2.0 กม.)"]
        RE["🏠 RealEstateListing (realestate)<br/>• listing_id (PK, 7 ห้อง)<br/>• latitude, longitude<br/>• rent_baht, area_sqm"]
        LC["🏢 LaborCompany (labor)<br/>• company_id (PK, 16 บริษัท)<br/>• latitude, longitude (ที่ทำงาน)<br/>• industry_th, employees"]
        LW["👷 LaborWorker (labor)<br/>• worker_id (PK, 316 คน)<br/>• company_id (FK)<br/>• monthly_salary, sample_weight<br/>• home_lat, home_lon"]
        VL["🏡 Village (villages)<br/>• village_code (PK, 43 หมู่บ้าน)<br/>• latitude, longitude<br/>• population, avg_income_per_person<br/>• data_year (2568 หลัก / 2567 สำรอง)"]
    end

    subgraph SUPPORT["Layer 2: ข้อมูลเชิงลึกกำลังซื้อเสริม (POS จ.อุบลฯ รหัสจังหวัด '34')"]
        PC["💳 PosCustomer (pos)<br/>• customer_id (PK, 650 คน)<br/>• province_code = '34'<br/>• member_tier, monthly_income<br/>• village_code"]
        PT["🧾 PosTransaction (pos)<br/>• txn_id (PK, 3,586 บิล ปี 2025)<br/>• store_code = 'S3401'<br/>• customer_id (Nullable)<br/>• txn_time (+07:00), total_amount, payment_method"]
        PS["🛒 PosStore (pos)<br/>• store_code = 'S3401'<br/>• province_code = '34'<br/>• registry_branch_no = '00082'"]
        PP["📦 PosProduct (pos)<br/>• sku (PK, 114 รายการ)<br/>• category, unit_price, unit_cost"]
        WS["🌡️ WeatherStation (weather)<br/>• station_id (PK, 4 สถานี)<br/>• latitude, longitude"]
        WD["🌧️ WeatherDaily (weather)<br/>• station_id (FK) + obs_date (unique)<br/>• temp_max/min, rainfall, pm25 (Nullable)"]
        TS["🚦 TrafficSensor (traffic)<br/>• sensor_id (PK, 2 จุด ถ.มิตรภาพ)<br/>• direction_th (ขาเข้า/ขาออก)<br/>• latitude, longitude"]
        TR["🚗 TrafficReading (traffic)<br/>• sensor_id (FK) + period_start (+07:00)<br/>• car/moto/heavy_count, avg_speed_kmh"]
        TT["📡 TelcoTower (telco)<br/>• tower_id (PK, 4 เสา CT34xxxx)<br/>• operator, technology (4G/5G)<br/>• latitude, longitude"]
        TF["📱 TelcoFootfall (telco)<br/>• tower_id (FK) + hour_start (+07:00)<br/>• active_users (Nullable < 20 คน)"]
        RGE["🏪 RegistryEstablishment (registry)<br/>• registration_no + branch_no (Unique, 22 แห่ง)<br/>• tsic_code, status (20 เปิด / 2 เลิก)<br/>• latitude, longitude (สาขา 00082 = POS S3401)"]
        RGH["📅 RegistryHoliday (registry)<br/>• holiday_date + holiday_name (26 รายการ ปี 2025)<br/>• holiday_type (national/substitute vs event)"]
        HO["🏥 HospitalOrganization (hospital)<br/>• hospital_code (PK, 3 แห่ง รพ.อุบลฯ/ป่าตาล/คลองใหม่)<br/>• beds (รวม 977 เตียง), latitude, longitude"]
        HP["🩺 HospitalPatient (hospital)<br/>• patient_id (1,089 HN → person_key 1,057 คน)<br/>• village_code, insurance_scheme"]
        HE["📋 HospitalEncounter (hospital)<br/>• encounter_id (2,103 ครั้ง ปี 2025)<br/>• start_time (+07:00), icd10_code (12 โรค)"]
        FS["🚒 FireStation (fire)<br/>• station_id (PK, 2 แห่ง FS3401/FS3402)<br/>• fire_engines (รวม 10 คัน), latitude, longitude"]
        FI["🔥 FireIncident (fire)<br/>• incident_id (125 รายงาน XML → 122 เหตุจริง ปี 2568)<br/>• reported_at (+07:00), incident_type, damage_baht"]
    end

    RE <-->|"Spatial Join (Haversine ≤ 2.0 กม.)<br/>เทียบพิกัดห้องเช่า กับ พิกัดบริษัท"| LC
    LC -->|"1 : N (ForeignKey: company_id)<br/>กรอง monthly_salary ≥ 35,000<br/>รวมค่า SUM(sample_weight)"| LW
    RE <-->|"Spatial Join (Haversine ≤ 2.0 กม.)<br/>เทียบพิกัดห้องเช่า กับ พิกัดหมู่บ้าน<br/>กรอง avg_income_per_person ≥ 100,000"| VL

    VL <-.->|"Key Join: village_code<br/>(ตรงกัน 602 / 650 คน ใน 11 หมู่บ้าน)"| PC
    PC <-.->|"Key Join: customer_id<br/>(บิลสมาชิกอุบล 1,798 บิล)"| PT
    PS -->|"Key Join: store_code ('S3401')"| PT

    WS -->|"1 : N (ForeignKey)"| WD
    WD <-.->|"Temporal Join: obs_date = DATE(txn_time +07:00)"| PT
    RE <-.->|"Nearest Station (Haversine)"| WS

    TS -->|"1 : N (ForeignKey)"| TR
    TR <-.->|"Hourly Join: period_start (+07:00) ↔ txn_time"| PT
    RE <-.->|"Spatial Proximity (0.55–2.42 กม.)"| TS

    TT -->|"1 : N (ForeignKey)"| TF
    TF <-.->|"Hourly Join: hour_start (+07:00) ↔ txn_time"| PT
    RE <-.->|"Spatial Proximity (0.58–1.50 กม.)"| TT

    PS <-.->|"Key Join: registry_branch_no = branch_no ('00082')<br/>ปลดล็อกพิกัดห้าง S3401 (15.191959, 104.874347)"| RGE
    RE <-.->|"Spatial Ecosystem (Haversine ≤ 2.0 กม.)<br/>กรองเฉพาะ status = 'ยังดำเนินกิจการ'"| RGE
    RGH <-.->|"Date Join (ยุบระดับวันก่อน Join):<br/>holiday_date ↔ DATE(txn_time +07:00)"| PT

    HO -->|"1 : N (ForeignKey)"| HP
    HP -->|"1 : N (ForeignKey)"| HE
    VL <-.->|"Key Join: village_code<br/>(ตรงกัน 930 HN; นอกจังหวัด 140; บ้านบ่อทอง 19)"| HP
    WD <-.->|"Daily Join: obs_date ↔ DATE(start_time +07:00)<br/>เทียบฝุ่น PM2.5 กับโรคทางเดินหายใจ (J069/J459)"| HE

    FS -->|"1 : N (ForeignKey)"| FI
    RE <-.->|"Safety & Proximity (FS3402 2.22–5.72 กม.;<br/>ไฟไหม้บ้านเรือน 6 เหตุในรัศมี ≤ 2.0 กม.)"| FI
    WD <-.->|"Seasonal/Daily Join: obs_date ↔ DATE(reported_at +07:00)<br/>เผาในที่โล่ง ก.พ.–เม.ย. (79.5%) ↔ PM2.5"| FI
```

---

## 3. ตารางสรุปวิธีเชื่อมข้อมูลครบทั้ง 3 มิติ (รหัส / พิกัด-รัศมี / ช่วงเวลา)

| คู่ตารางที่เชื่อมกัน | ประเภทการเชื่อม | คอลัมน์ / เงื่อนไขที่ใช้เชื่อม | มิติช่วงเวลา (Temporal) | บทบาทในการวิเคราะห์ |
| :--- | :--- | :--- | :--- | :--- |
| **`RealEstateListing` $\leftrightarrow$ `LaborCompany`** | **เชิงพื้นที่ (Spatial Radius)** | คำนวณระยะทาง Haversine ระหว่าง `(RE.latitude, RE.longitude)` กับ `(LC.latitude, LC.longitude)` **$\le 2.0$ กม.** | ข้อมูลสำรวจปัจจุบัน | คัดกรองบริษัทที่ตั้งอยู่ในรัศมี 2 กม. รอบห้องเช่าแต่ละแห่ง |
| **`LaborCompany` $\leftrightarrow$ `LaborWorker`** | **เชิงรหัส (ForeignKey `1:N`)** | `LaborWorker.company_id = LaborCompany.id` พร้อมกรอง `monthly_salary >= 35000` | ข้อมูลสำรวจปัจจุบัน | ประมาณการจำนวนพนักงานรายได้สูงจาก `SUM(sample_weight)` |
| **`RealEstateListing` $\leftrightarrow$ `Village`** | **เชิงพื้นที่ (Spatial Radius)** | คำนวณระยะทาง Haversine ระหว่าง `(RE.latitude, RE.longitude)` กับ `(Village.latitude, Village.longitude)` **$\le 2.0$ กม.** พร้อมกรอง `avg_income_per_person >= 100000` | **ปี พ.ศ. 2568 เป็นหลัก** หากขาดหายใช้ **ปี พ.ศ. 2567** (ตัดแถวที่ว่างทั้ง 2 ปีออก) | นับจำนวนประชากร (`SUM(population)`) ของหมู่บ้านรายได้สูงรอบห้องเช่า |
| **`Village` $\leftrightarrow$ `PosCustomer`** | **เชิงรหัส (`village_code`)** | `Village.village_code = PosCustomer.village_code` (รหัสหมู่บ้าน 8 หลักขึ้นต้นด้วย `34`) | ข้อมูลสมาชิกสะสม | **(Insight เสริม)** ดูจำนวนสมาชิกห้าง รายได้ต่อเดือน และกำลังซื้อจริงในแต่ละหมู่บ้าน |
| **`PosCustomer` $\leftrightarrow$ `PosTransaction`** | **เชิงรหัส (`customer_id`)** | `PosCustomer.customer_id = PosTransaction.customer_id` (รหัสรูปแบบ `C-xxxxxx`, รองรับบิลขาจรที่เป็น `NULL`) | **1 ม.ค. – 31 ธ.ค. 2025** (เขตเวลาไทย `+07:00`) | **(Insight เสริม)** วิเคราะห์ยอดซื้อต่อตะกร้า ช่วงเวลาขายดี และวิธีชำระเงินตามระดับสมาชิก |
| **`PosStore` $\leftrightarrow$ `PosTransaction`** | **เชิงรหัส (`store_code`)** | `PosStore.store_code = PosTransaction.store_code` (`"S3401"`) | ปี ค.ศ. 2025 | **(Insight เสริม)** กรองเฉพาะธุรกรรมที่เกิดในสาขาไฮเปอร์มาร์เก็ต จ.อุบลราชธานี |
| **`WeatherStation` $\leftrightarrow$ `WeatherDaily`** | **เชิงรหัส (ForeignKey `1:N`)** | `WeatherDaily.station_id` + unique `(station, obs_date)` | **1 ม.ค. – 31 ธ.ค. 2025** | เก็บค่าตรวจวัดรายวันต่อสถานี |
| **`WeatherDaily` $\leftrightarrow$ `PosTransaction`** *(ทำใน `integration`)* | **เชิงเวลา (Temporal)** | `WeatherDaily.obs_date = DATE(PosTransaction.txn_time)` ในเขตเวลา `+07:00` (ใช้สถานี `ST376` เมืองอุบลฯ เป็นตัวแทน) | ปี ค.ศ. 2025 รายวัน | **(Insight เสริม)** ฝน/PM2.5/อุณหภูมิ กระทบยอดขายรายวันหรือไม่ — วันที่สถานีไม่มีข้อมูลต้องตัดออก ห้ามเติมค่า |
| **`RealEstateListing` $\leftrightarrow$ `WeatherStation`** *(ทำใน `integration`)* | **เชิงพื้นที่ (Nearest)** | Haversine หา `station_id` ที่ใกล้ห้องเช่าที่สุด | ปี ค.ศ. 2025 | **(Insight เสริม)** แสดงค่าเฉลี่ย PM2.5/ฝนของทำเล ไม่นำไปรวมในคะแนนหลัก |
| **`TrafficSensor` $\leftrightarrow$ `TrafficReading`** | **เชิงรหัส (ForeignKey `1:N`)** | `TrafficReading.sensor_id` + unique `(sensor, period_start)` | **1 ม.ค. – 31 ธ.ค. 2025** (`period_start = period_end - 1 ชม.` เวลาไทย `+07:00`) | เก็บปริมาณรถรายชั่วโมงแยกประเภท (`รถยนต์นั่ง`, `มอเตอร์ไซค์`, `รถใหญ่`) และความเร็วเฉลี่ย |
| **`TrafficReading` $\leftrightarrow$ `PosTransaction`** *(ทำใน `integration`)* | **เชิงเวลา (Hourly / Daily)** | `TrafficReading.period_start` (`00:00–23:00` `+07:00`) เทียบชั่วโมงและวันของ `PosTransaction.txn_time` | ปี ค.ศ. 2025 | **(Insight เสริม)** เทียบชั่วโมงเร่งด่วนบน ถ.มิตรภาพ กับชั่วโมงพีคการซื้อสินค้าหน้าร้าน |
| **`RealEstateListing` $\leftrightarrow$ `TrafficSensor`** *(ทำใน `integration`)* | **เชิงพื้นที่ (Spatial Proximity)** | Haversine เทียบพิกัดห้องเช่ากับ `TS34879`/`TS34960` บน ถ.มิตรภาพ (ห่างเพียง `0.55–2.42` กม.) | ปี ค.ศ. 2025 | **(Insight เสริม)** ประเมินปริมาณรถยนต์นั่งผ่านโซนทำเล (`59.1%` ของรถทั้งหมด ~11,868 คัน/วัน) เพื่อวางแผนที่จอดรถ |
| **`TelcoTower` $\leftrightarrow$ `TelcoFootfall`** | **เชิงรหัส (ForeignKey `1:N`)** | `TelcoFootfall.tower_id` + unique `(tower, hour_start)` | **1 ม.ค. – 31 ธ.ค. 2025** (แปลงจากไฟล์ UTC `.jsonl.gz` `2024-12-31..2025-12-31` เป็นเวลาไทย `+07:00`) | เก็บจำนวนผู้ใช้งานมือถือรายชั่วโมงต่อเสาสัญญาณ (`active_users` เป็น `NULL` เมื่อต่ำกว่า 20 คน) |
| **`RealEstateListing` $\leftrightarrow$ `TelcoTower`** *(ทำใน `integration`)* | **เชิงพื้นที่ (Spatial Proximity)** | Haversine เทียบพิกัดห้องเช่ากับเสา `CT340067`, `CT340068`, `CT340069`, `CT340130` (ห่างเสาใกล้สุดเพียง `0.58–1.50` กม.) | ปี ค.ศ. 2025 | **(Insight เสริม)** วัดความหนาแน่นของผู้คนจริงในพื้นที่รายชั่วโมง (เสา `CT340068` สูงสุดเฉลี่ย `1,633.3` คน/ชม.) |
| **`PosStore` $\leftrightarrow$ `RegistryEstablishment`** *(ทำใน `integration`)* | **เชิงรหัส (`registry_branch_no` = `branch_no`)** | `PosStore.registry_branch_no = RegistryEstablishment.branch_no` (`"00082"`, เลขทะเบียน `0345561000123`) | ข้อมูลทะเบียนปัจจุบัน | **(Insight เสริม)** ปลดล็อกพิกัดจริงของห้าง `S3401` (`EDA ไฮเปอร์ อุบลราชธานี 1` ถ.พหลโยธิน ต.แสนสุข `15.191959, 104.874347` ห่างห้องเช่า `0.76–2.62` กม.) |
| **`RealEstateListing` $\leftrightarrow$ `RegistryEstablishment`** *(ทำใน `integration`)* | **เชิงพื้นที่ (Spatial Radius)** | Haversine $\le 2.0$ กม. พร้อมกรอง `status == "ยังดำเนินกิจการ"` (`is_active == True`) | พ.ศ. 2557–2568 | **(Insight เสริม)** สำรวจความหนาแน่นร้านค้า แม่เหล็กไฮเปอร์มาร์เก็ต (`TSIC 47111` 2 แห่ง) และคัดร้าน `เลิกกิจการ` 2 แห่งออกจากการนับคู่แข่ง |
| **`RegistryHoliday` $\leftrightarrow$ `PosTransaction` / `Traffic` / `Telco`** *(ทำใน `integration`)* | **เชิงเวลา (Daily Calendar)** | `RegistryHoliday.holiday_date = DATE(timestamp +07:00)` โดย **ต้องยุบเป็นระดับวันก่อน Join** | **ปี ค.ศ. 2025** (`24` วันไม่ซ้ำ จาก `26` รายการ) | **(Insight เสริม)** เทียบยอดขาย/ปริมาณคนในวันหยุดราชการ (`22` วัน `national`+`substitute`) กับวันแคมเปญออนไลน์ (`11.11`, `12.12`) โดยไม่เกิดยอดเบิ้ลในวันสงกรานต์ (`13–14 เม.ย.`) |
| **`Village` $\leftrightarrow$ `HospitalPatient`** *(ทำใน `integration`)* | **เชิงรหัส (`village_code`)** | `Village.village_code = HospitalPatient.village_code` พร้อมนับคนไม่ซ้ำด้วย `person_key` | ทะเบียนสะสม + ผู้ใช้บริการปี 2025 | **(Insight เสริม)** ดูสัดส่วนสิทธิข้าราชการ/ประกันสังคม และความชุกโรค NCDs (`I10` ความดัน, `E119` เบาหวาน) ต่อหมู่บ้านเพื่อคัดสรรสินค้าอาหารสุขภาพ (ตรงกับ `Village` 930 HN, ต่างจังหวัด 140 HN, หมู่บ้าน `34010702` ที่ถูกตัดจาก จปฐ. 19 HN) |
| **`WeatherDaily` $\leftrightarrow$ `HospitalEncounter`** *(ทำใน `integration`)* | **เชิงเวลา (Daily)** | `WeatherDaily.obs_date = DATE(HospitalEncounter.start_time +07:00)` | **ปี ค.ศ. 2025** | **(Insight เสริม)** วิเคราะห์ความสัมพันธ์ระหว่างช่วงฝุ่น PM2.5 สูง/ฤดูฝน กับการมารับบริการโรคทางเดินหายใจ (`J069` 747 ครั้ง — อันดับ 1 หลังยุบรวม `J06.9`+`J069`) |
| **`RealEstateListing` $\leftrightarrow$ `HospitalOrganization`** *(ทำใน `integration`)* | **เชิงพื้นที่ (Nearest)** | Haversine เทียบพิกัดห้องเช่ากับ รพ.ทั้ง 3 แห่ง (รพ.อุบลราชธานี `34028` ใกล้สุด `5.35–7.31` กม.) | ปัจจุบัน | **(Insight เสริม)** แสดงระยะเข้าถึงโรงพยาบาลหลักของจังหวัด (อยู่นอกรัศมี 2.0 กม. ทั้งหมด จึงใช้เป็นบริบทระดับหมู่บ้าน/จังหวัด) |
| **`RealEstateListing` $\leftrightarrow$ `FireStation` / `FireIncident`** *(ทำใน `integration`)* | **เชิงพื้นที่ (Spatial Safety)** | Haversine เทียบพิกัดห้องเช่ากับสถานีดับเพลิง `FS3402` (`2.22–5.72` กม.) และเหตุเพลิงไหม้จริง (`is_duplicate_report == False`) | **ปี พ.ศ. 2568 (ค.ศ. 2025)** | **(Insight เสริม)** ประเมินความปลอดภัยอาคารและประกันภัยสต็อกสินค้านำเข้า (เหตุไฟไหม้ `บ้านเรือน` ทั้ง 6 ครั้งของจังหวัดเกิดในเขตเมือง $\le 2.0$ กม. รอบห้องเช่า เสียหายรวม 2.64 ล้านบาท = `69.5%` ของความเสียหายทั้งจังหวัด) |
| **`FireIncident` $\leftrightarrow$ `WeatherDaily` / `HospitalEncounter`** *(ทำใน `integration`)* | **เชิงเวลา (Daily / Monthly)** | `DATE(FireIncident.reported_at +07:00)` เทียบกับ `WeatherDaily.obs_date` (`pm25_ugm3`) และ `HospitalEncounter` (`J069`) | **ปี ค.ศ. 2025** | **(Insight เสริม)** อธิบายต้นตอฝุ่นควันช่วง ก.พ.–เม.ย. (`79.5%` ของเหตุไฟไหม้เกิดจากการเผาในที่โล่ง สอดคล้องกับช่วงฝุ่น PM2.5 พุ่งสูงและยอดป่วยทางเดินหายใจ) |

---

## 4. รายละเอียดแหล่งข้อมูลและจำนวนข้อมูลจริงในฐานข้อมูลปัจจุบัน

| แอป (`apps/*`) | แหล่งต้นทาง & การยืนยันตัวตน | ตารางหลักใน SQLite | จำนวนข้อมูลจริง (จ.อุบลฯ) | ปัญหาคุณภาพข้อมูลที่พบและวิธีจัดการ |
| :--- | :--- | :--- | :--- | :--- |
| **`realestate`** | `sim-realestate` (HTML Scrape + Header `X-API-Key`) | `RealEstateListing` | **7 ห้องเช่า** | • ค่าเช่า/พื้นที่ติดหน่วยภาษาไทย (`฿18,300 / เดือน`, `87 ตร.ม.`) $\rightarrow$ แปลงเป็น `float` ล้วน<br/>• แท็ก `<h1>` เป็นชื่อเว็บ $\rightarrow$ ดึงชื่อประกาศจริงจาก `<h2>`<br/>• ติด Rate Limit 409/429 ง่าย $\rightarrow$ มี Cache + DB Fallback |
| **`labor`** | `sim-labor` (`/api/companies` JSON + HTTP Basic Auth) | `LaborCompany`, `LaborWorker` | **16 บริษัท / 316 ลูกจ้าง** *(เงินเดือน $\ge 35k$ จำนวน 98 คน = น้ำหนักรวม 619.82 คน)* | • `workers` ซ้อนเป็น JSON array ในบริษัท $\rightarrow$ Flatten แยกเป็น 2 ตารางผูก FK<br/>• `registration_no` ว่าง 3 บริษัท $\rightarrow$ รองรับค่า `NULL`<br/>• แบ่งหน้า `offset`/`limit` $\rightarrow$ วนดึงครบทุกหน้าและตรวจเทียบกับ `total` |
| **`villages`** | `sim-villages` (`/jpt/report.xlsx` Excel 2 Sheets + Header `X-API-Key`) | `Village` | **43 หมู่บ้าน** *(จากต้นทาง 44 แห่ง; เข้าเกณฑ์ $\ge 100k$ จำนวน 1 แห่ง คือ `34151502` บ้านโพธิ์ไทร 131,204 บ./ปี)* | • 3 แถวแรกเป็นหัวรายงาน $\rightarrow$ เริ่มอ่านคอลัมน์ที่แถว 4<br/>• `34152601` ปี 2568 ว่าง $\rightarrow$ Fallback ใช้แถวปี 2567 แทน<br/>• `34010702` (บ้านบ่อทอง) ว่างทั้ง 2 ปี $\rightarrow$ ตัดออกและบันทึกใน `VillageSyncMeta` |
| **`pos`** | `sim-pos` (`/v1/*` JSON Cursor Pagination + Header `X-API-Key`) | `PosStore`, `PosProduct`, `PosCustomer`, `PosTransaction` | **1 สาขา (`S3401`), 114 สินค้า, 650 สมาชิกอุบลฯ, 3,586 ใบเสร็จ** *(ยอดรวม 9.89 ล้านบาท)* | • ใช้รหัสจังหวัด `"34"` แทนชื่อภาษาไทย `"อุบลราชธานี"`<br/>• จำกัด 60 req/นาที $\rightarrow$ ดึงครั้งเดียวเก็บลง SQLite แบบ `bulk_create` + Retry เมื่อติด 429<br/>• เวลาใบเสร็จเป็น `+07:00` $\rightarrow$ แปลงเขตเวลาไทยตรงกันทั้งขาเข้าและขาออก |
| **`weather`** | `sim-weather` (`/data/stations`, `/data/daily` JSON + Query `?appid=`) | `WeatherStation`, `WeatherDaily`, `WeatherSyncMeta` | **4 สถานี (ST135 วารินฯ, ST278 เดชอุดม, ST320 โขงเจียม, ST376 เมืองอุบลฯ), 1,430 แถวรายวัน ปี 2025** | • `/data/daily` ขอได้ ≤ 31 วัน $\rightarrow$ แบ่งดึงทีละเดือน (48 request + 1)<br/>• ค่าวัดไม่ได้เป็น `-999` $\rightarrow$ แปลงเป็น `None` (PM2.5 หาย 11 ค่า)<br/>• วันไม่มีแถว 30 วัน (ST135: 10, ST278: 6, ST320: 4, ST376: 10) $\rightarrow$ บันทึก `missing_day` ใน `WeatherSyncMeta.quality` ไม่เติมค่า<br/>• API key อยู่ใน URL $\rightarrow$ ลบออกจากข้อความ error และตัด exception chain |
| **`traffic`** | `sim-traffic` (`POST /oauth/token` Bearer อายุ 5 นาที + `/api/sensors` GeoJSON + `/api/readings`) | `TrafficSensor`, `TrafficReading`, `TrafficSyncMeta` | **2 เซนเซอร์ (`TS34879` ขาเข้า & `TS34960` ขาออก ถ.มิตรภาพ), 17,431 แถวรายชั่วโมง ปี 2025** *(รถสะสม 4.33 ล้านคัน, รถยนต์นั่ง 59.1%)* | • Token หมดอายุใน 5 นาที (401) $\rightarrow$ Auto-refresh ขอใหม่ระหว่างซิงค์<br/>• GeoJSON พิกัดเรียง `[lon, lat]` $\rightarrow$ สลับเป็น `(lat, lon)` + Validate พิกัดไทย<br/>• `period_end` เวลา `00:00` คือชั่วโมง `23:00–24:00` ของวันก่อนหน้า $\rightarrow$ แปลงเป็น `period_start = period_end - 1 ชม.`<br/>• ขาดข้อมูลรวม 89 ชม. (TS34879: 48, TS34960: 41) $\rightarrow$ บันทึกใน `TrafficSyncMeta.quality` ไม่เติมค่า 0 |
| **`telco`** | `sim-telecom` (`/v1/towers` + `/v1/files/*.jsonl.gz` 366 ไฟล์ + Header `Bearer <X_API_Key>`) | `TelcoTower`, `TelcoFootfall`, `TelcoSyncMeta` | **4 เสาสัญญาณ (`CT340067`, `CT340068`, `CT340069`, `CT340130`), 35,040 แถวรายชั่วโมง ปี 2025** *(ได้รับครบ 100%)* | • ไม่มีชื่อจังหวัดใน `/v1/towers` $\rightarrow$ สกัดรหัส `"34"` จาก `tower_id` (`CT34xxxx`)<br/>• สุ่มตอบ HTTP 503 ~10% $\rightarrow$ Retry with Backoff สูงสุด 6 ครั้ง + ดึงขนาน 8 workers<br/>• ไฟล์แบ่งวันตาม UTC $\rightarrow$ ดึงตั้งแต่ `2024-12-31` (`17:00Z = 00:00+07:00`) เพื่อให้ครบปีไทย 2025<br/>• `CT340130` มี `active_users: null` 726 ชม. (ต่ำกว่าเกณฑ์ปิดบัง `< 20` คน) $\rightarrow$ แยกนับจากชั่วโมงขาดหาย ไม่แปลงเป็น 0 |
| **`registry`** | `sim-registry` (`/download/commerce_registry.csv` `TIS-620/cp874`, `/api/search` JSON คีย์ไทยสำรอง, `/download/holidays.csv` UTF-8 — Open Data ไม่ใช้คีย์) | `RegistryEstablishment`, `RegistryHoliday`, `RegistrySyncMeta` | **22 กิจการ จ.อุบลฯ** *(เปิดอยู่ 20 / เลิกกิจการ 2, รวมสาขา `00082` = `S3401`)* และ **26 รายการวันหยุด/กิจกรรมปี 2025** *(24 วันไม่ซ้ำ: ราชการ 22 วัน + แคมเปญ `11.11`/`12.12` 2 วัน)* | • CSV ทะเบียนพาณิชย์เข้ารหัส `TIS-620 (cp874)` และวันที่เป็น `วว/ดด/ปปปป` พ.ศ. $\rightarrow$ ถอดรหัส `cp874` แบบ strict และแปลงเป็น `date` ค.ศ.<br/>• `เลขสาขา` ว่าง 20/22 แห่ง และมีชื่อร้านซ้ำคนละทะเบียน (`ครัวริมมูล`, `ทองดี โมบาย`) $\rightarrow$ Normalize `branch_no=""` และใช้ Unique `(registration_no, branch_no)`<br/>• มีร้าน `เลิกกิจการ` 2 แห่ง (`ข้าวหอม มินิมาร์ท`, `ครัวทองดี`) $\rightarrow$ แยกแฟล็ก `is_active` ไม่ปนเป็นคู่แข่งปัจจุบัน<br/>• `holidays.csv` มีวันซ้ำ 2 วัน (`13–14 เม.ย. 2025` วันละ 2 แถว) และปน `shopping_event` (`11.11`, `12.12`) $\rightarrow$ แยก `is_official_holiday` ป้องกันยอดเบิ้ลตอน Join |
| **`hospital`** | `sim-hospital` (`/fhir/Organization`, `/fhir/Patient`, `/fhir/Encounter` FHIR R4 Bundle + Header `Bearer <X_API_Key>`) | `HospitalOrganization`, `HospitalPatient`, `HospitalEncounter`, `HospitalSyncMeta` | **3 โรงพยาบาล จ.อุบลฯ (`977` เตียง), `1,089` HN (`1,057` คนไม่ซ้ำ; รับบริการปี 2025 จริง `760` คน), `2,103` Encounter ปี 2025** | • รหัส ICD-10 ปนทั้งมีจุดและไม่มีจุด (`J06.9` vs `J069` รวม 20 รูปแบบ) $\rightarrow$ Normalize ตัดจุดเหลือ `12` โรคจริง (`J069` ขึ้นอันดับ 1 ที่ 747 ครั้ง)<br/>• คนเดียวมี 2 HN ข้ามโรงพยาบาล 32 คน $\rightarrow$ นับคนไม่ซ้ำด้วย `person_key` (`1,057` คน)<br/>• `registered_date` ก่อนวันเกิด 88 HN $\rightarrow$ บันทึก issue ไม่ใช้คำนวณอายุ<br/>• `village_code` ต่างจังหวัด 140 HN (`33` ศรีสะเกษ 139, `37` อำนาจเจริญ 1) + หมู่บ้าน `34010702` บ้านบ่อทอง 19 HN $\rightarrow$ คัดแยกชัดเจนและแสดงผลเฉพาะสถิติรวมไม่เปิดเผย PII |
| **`fire`** | `sim-fire` (`/ws/stations.xml`, `/ws/incidents.xml?month=2568-MM` Legacy XML + Header `X-API-Key`) | `FireStation`, `FireIncident`, `FireSyncMeta` | **2 สถานีดับเพลิง (`FS3401`, `FS3402` รถรวม `10` คัน), `125` รายงาน XML ปี พ.ศ. 2568 $\rightarrow$ ยุบรวมเหลือ `122` เหตุการณ์จริง** *(เสียหายจริง 3.79 ล้านบาท, บ้านเรือน 6 เหตุ = 69.5%)* | • พารามิเตอร์เดือนและวันเวลาเป็นปี พ.ศ. (`2568-01..12`, `วว/ดด/ปปปป ชช:นน`) $\rightarrow$ แปลงเป็น ค.ศ. `+07:00` พร้อมบล็อก `<!DOCTYPE`/`<!ENTITY`<br/>• เหตุ `#5360` สลับช่อง `latitude`/`longitude` (`104.618724, 15.198297`) $\rightarrow$ สลับกลับอัตโนมัติพร้อมติดแฟล็ก `coords_swapped`<br/>• เหตุเดียวกันถูกแจ้งซ้ำต่างช่องทาง 3 คู่ (ห่าง 31–53 ม. / 4–8 นาที) $\rightarrow$ จัดคลัสเตอร์ป้องกันยอดเสียชีวิต/บาดเจ็บ/ความเสียหายเบิ้ล<br/>• แท็ก `<response_minutes>` ว่าง 7 แถว (กู้คืนจากคลัสเตอร์ได้ 3 แถว เหลือเหตุหลักขาดจริง 4 เหตุ) $\rightarrow$ เก็บเป็น `None` ไม่แปลงเป็น 0 |

---

## 5. กฎเหล็กกันพลาดสำหรับขั้นตอนคำนวณใน `apps/integration`

1. **พิกัดฝั่งแรงงานต้องใช้พิกัด "สถานที่ทำงาน" เท่านั้น:**
   - เกณฑ์โจทย์ระบุว่า *"และสถานที่ทำงานอยู่ในรัศมี 2 กม."* ดังนั้นต้องวัดระยะทางจาก `(RealEstateListing.latitude, longitude)` ไปยัง **`(LaborCompany.latitude, longitude)`** (ห้ามเผลอวัดไปที่ `LaborWorker.home_lat, home_lon`)
2. **ห้ามนับจำนวนแถวลูกจ้างตรงๆ ต้องใช้ `sample_weight`:**
   - ใช้ผลรวม `SUM(LaborWorker.sample_weight)` ของลูกจ้างที่ `monthly_salary >= 35000` ในบริษัทที่อยู่ในรัศมี $\le 2.0$ กม.
3. **ป้องกันการนับซ้ำ:**
   - ต่อ 1 ห้องเช่า บริษัทแต่ละแห่ง (`company_id`) และหมู่บ้านแต่ละแห่ง (`village_code`) ต้องถูกนับเพียงครั้งเดียว (แต่บริษัทหรือหมู่บ้านเดียวกันสามารถอยู่ในรัศมี 2 กม. ของห้องเช่ามากกว่า 1 ห้องได้ หากห้องเช่าตั้งอยู่ใกล้กัน)
4. **แยกตัวเลขคะแนนหลักออกจากข้อมูล POS อย่างชัดเจน:**
   - สูตรจัดอันดับใช้เฉพาะ `พนักงานเป้าหมาย (ถ่วงน้ำหนัก) + ประชากรหมู่บ้านเป้าหมาย` ส่วนยอดซื้อ POS ของหมู่บ้านในรัศมีให้นำไปแสดงเป็นคอลัมน์/กราฟ Insight ประกอบการตัดสินใจเท่านั้น
