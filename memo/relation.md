# แผนผังความสัมพันธ์และการเชื่อมโยงข้อมูล (Data Relationships & Linkage Map)

เอกสารนี้สรุปแหล่งข้อมูล ตารางในฐานข้อมูล SQLite คอลัมน์ที่ใช้เชื่อมโยง และขอบเขตการวิเคราะห์ของโปรเจกต์กลุ่ม 4 (**ร้านสินค้านำเข้าและอาหารพรีเมียม จ.อุบลราชธานี**) รวมทั้งบันทึกว่า relationship ใดถูกใช้จริงใน `integration`

---

## 1. การแบ่งระดับการใช้ข้อมูล (2-Track Strategy)

1. **Track 1 — Baseline ตามโจทย์:** ใช้ `RealEstateListing` เชื่อมเชิงพื้นที่กับสถานที่ทำงาน `LaborCompany` และ `Village` ภายใน 2 กม.; กรองเงินเดือนและรายได้ตามเกณฑ์ แล้วรวม `sample_weight` กับประชากรหมู่บ้านเพื่อแสดงองค์ประกอบและลำดับ baseline ของทั้ง 7 ทำเล
2. **Track 2 — หลักฐานเชิงธุรกิจ:** แสดง POS, registry, premises, traffic, telco, weather, fire และข้อมูล `HospitalOrganization` เป็นตัวชี้วัดแยกตามทำเล พร้อมที่มา ช่วงข้อมูล และคำเตือน
3. **ไม่รวมเป็นคะแนน:** Track 2 ไม่ถูกบวกเข้า baseline และไม่มีคะแนนรวมธุรกิจ; หลักฐานเป็นข้อมูลสังเกตหรือ proxy ไม่ใช่การพยากรณ์ยอดขายหรือผลเชิงเหตุและผล
4. **เวลาและข้อจำกัด:** `/integration/` อ่าน snapshot จากฐานข้อมูลแบบ read-only; POS ใช้ปี 2025 และเวลาไทย (`Asia/Bangkok`); หลักฐานส่วนใหญ่เป็นข้อมูลปี 2025 จึงไม่ใช่อุปสงค์ปัจจุบันในปี 2026 รายงานแสดงช่วงเวลาที่มีข้อมูลจริง ไม่เติม missing/null เป็นศูนย์
5. **ความเป็นส่วนตัว:** ไม่แสดงรหัสหรือจำนวนสมาชิก POS แยกตามหมู่บ้าน และซ่อนกลุ่มสมาชิกที่มีจำนวนน้อยกว่า 10; ไม่โหลดหรือใช้ `HospitalPatient`/`HospitalEncounter` ใน Integration และไม่แสดงข้อมูลรายบุคคลหรือเจ้าของกิจการ

---

## 2. แผนผังความสัมพันธ์ของตารางทั้งหมด (ER & Spatial Linkage Diagram)

แผนภาพนี้แสดงโครงสร้างตารางและความสัมพันธ์ที่อาจเชื่อมกันได้; ไม่ได้หมายความว่าทุกเส้นเป็นการ join ที่ Integration ใช้จริง รายการ join ที่ใช้งานจริงและสิ่งที่อยู่นอกขอบเขตสรุปไว้ในหัวข้อ 3 โดยเฉพาะข้อมูลผู้ป่วยและ Encounter ที่ไม่ถูกโหลดหรือวิเคราะห์

```mermaid
flowchart TB
    subgraph CORE["Track 1: Baseline ตามโจทย์ (รัศมี ≤ 2.0 กม.)"]
        RE["🏠 RealEstateListing (realestate)<br/>• listing_id (PK, 7 ห้อง)<br/>• latitude, longitude<br/>• rent_baht, area_sqm"]
        LC["🏢 LaborCompany (labor)<br/>• company_id (PK, 16 บริษัท)<br/>• latitude, longitude (ที่ทำงาน)<br/>• industry_th, employees"]
        LW["👷 LaborWorker (labor)<br/>• worker_id (PK, 316 คน)<br/>• company_id (FK)<br/>• monthly_salary, sample_weight<br/>• home_lat, home_lon"]
        VL["🏡 Village (villages)<br/>• village_code (PK, 43 หมู่บ้าน)<br/>• latitude, longitude<br/>• population, avg_income_per_person<br/>• data_year (2568 หลัก / 2567 สำรอง)"]
    end

    subgraph SUPPORT["Track 2: หลักฐานธุรกิจและบริบทพื้นที่"]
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
        HP["🩺 HospitalPatient<br/>มีในฐานข้อมูล; ไม่โหลด/ไม่ใช้ใน Integration"]
        HE["📋 HospitalEncounter<br/>มีในฐานข้อมูล; ไม่โหลด/ไม่ใช้ใน Integration"]
        FS["🚒 FireStation (fire)<br/>• station_id (PK, 2 แห่ง FS3401/FS3402)<br/>• fire_engines (รวม 10 คัน), latitude, longitude"]
        FI["🔥 FireIncident (fire)<br/>• incident_id (125 รายงาน XML → 122 เหตุจริง ปี 2568)<br/>• reported_at (+07:00), incident_type, damage_baht"]
    end

    RE <-->|"Spatial Join (Haversine ≤ 2.0 กม.)<br/>เทียบพิกัดห้องเช่า กับ พิกัดบริษัท"| LC
    LC -->|"1 : N (ForeignKey: company_id)<br/>กรอง monthly_salary ≥ 35,000<br/>รวมค่า SUM(sample_weight)"| LW
    RE <-->|"Spatial Join (Haversine ≤ 2.0 กม.)<br/>เทียบพิกัดห้องเช่า กับ พิกัดหมู่บ้าน<br/>กรอง avg_income_per_person ≥ 100,000"| VL

    VL <-.->|"มีความสัมพันธ์ village_code ในฐานข้อมูล<br/>Integration ไม่แสดงจำนวนสมาชิกแยกตามหมู่บ้าน"| PC
    PC <-.->|"ความสัมพันธ์ในฐานข้อมูลเท่านั้น<br/>ไม่เชื่อมสมาชิกกับใบเสร็จรายบุคคลใน Integration"| PT
    PS -->|"Key Join: store_code ('S3401')"| PT

    WS -->|"1 : N (ForeignKey)"| WD
    WD <-.->|"ไม่ join POS โดยตรง<br/>สรุปสภาพอากาศของสถานีใกล้ทำเล"| PT
    RE <-.->|"Nearest Station (Haversine)"| WS

    TS -->|"1 : N (ForeignKey)"| TR
    TR <-.->|"ไม่ join กับ POS<br/>สรุปค่าจาก sensor ใกล้ทำเลตามเวลาไทย"| PT
    RE <-.->|"Spatial Proximity (0.55–2.42 กม.)"| TS

    TT -->|"1 : N (ForeignKey)"| TF
    TF <-.->|"ไม่ join กับ POS<br/>คงค่า active_users ที่ปกปิดเป็น unknown"| PT
    RE <-.->|"Spatial Proximity (0.58–1.50 กม.)"| TT

    PS <-.->|"เทียบ registry_branch_no กับ branch_no<br/>เลขสาขาอย่างเดียว; ไม่ยืนยันเลขทะเบียน"| RGE
    RE <-.->|"Spatial Ecosystem (Haversine ≤ 2.0 กม.)<br/>กรองเฉพาะ status = 'ยังดำเนินกิจการ'"| RGE
    RGH <-.->|"Join POS ตามวันเวลาไทย<br/>นับบิลวันหยุด/กิจกรรมเทียบวันอื่น"| PT

    HO -.->|"ความสัมพันธ์ในฐานข้อมูลเท่านั้น<br/>Integration ใช้เฉพาะองค์กรสถานพยาบาล"| HP
    HP -.->|"ไม่ใช้ใน Integration"| HE
    VL -.->|"ไม่ join ข้อมูลผู้ป่วย"| HP
    WD -.->|"ไม่ join กับ Encounter"| HE

    FS -->|"1 : N (ForeignKey)"| FI
    RE <-.->|"Spatial context: เหตุไม่ซ้ำภายใน 2 กม.<br/>ยุบรายงานด้วย cluster_primary_id"| FI
    WD <-.->|"ไม่ join fire กับสภาพอากาศใน Integration"| FI
```

---

## 3. ตารางสรุปวิธีเชื่อมข้อมูลครบทั้ง 3 มิติ (รหัส / พิกัด-รัศมี / ช่วงเวลา)

| คู่ตารางที่เชื่อมกัน | ประเภทการเชื่อม | คอลัมน์ / เงื่อนไขที่ใช้เชื่อม | มิติช่วงเวลา (Temporal) | บทบาทในการวิเคราะห์ |
| :--- | :--- | :--- | :--- | :--- |
| **`RealEstateListing` $\leftrightarrow$ `LaborCompany`** | **เชิงพื้นที่ (Spatial Radius)** | คำนวณระยะทาง Haversine ระหว่าง `(RE.latitude, RE.longitude)` กับ `(LC.latitude, LC.longitude)` **$\le 2.0$ กม.** | ข้อมูลสำรวจปัจจุบัน | คัดกรองบริษัทที่ตั้งอยู่ในรัศมี 2 กม. รอบห้องเช่าแต่ละแห่ง |
| **`LaborCompany` $\leftrightarrow$ `LaborWorker`** | **เชิงรหัส (ForeignKey `1:N`)** | `LaborWorker.company_id = LaborCompany.id` พร้อมกรอง `monthly_salary >= 35000` | ข้อมูลสำรวจปัจจุบัน | ประมาณการจำนวนพนักงานรายได้สูงจาก `SUM(sample_weight)` |
| **`RealEstateListing` $\leftrightarrow$ `Village`** | **เชิงพื้นที่ (Spatial Radius)** | คำนวณระยะทาง Haversine ระหว่าง `(RE.latitude, RE.longitude)` กับ `(Village.latitude, Village.longitude)` **$\le 2.0$ กม.** พร้อมกรอง `avg_income_per_person >= 100000` | **ปี พ.ศ. 2568 เป็นหลัก** หากขาดหายใช้ **ปี พ.ศ. 2567** (ตัดแถวที่ว่างทั้ง 2 ปีออก) | นับจำนวนประชากร (`SUM(population)`) ของหมู่บ้านรายได้สูงรอบห้องเช่า |
| **`Village` $\leftrightarrow$ `PosCustomer`** | **มีความสัมพันธ์ `village_code` ในฐานข้อมูล; ไม่ใช้เชิงพื้นที่ใน Integration** | ไม่ join กับ listing และไม่แสดงรหัสหรือจำนวนสมาชิกแยกตามหมู่บ้าน; สรุปเฉพาะระดับสมาชิกแบบรวม โดยซ่อนกลุ่มที่มีน้อยกว่า 10 | ข้อมูลสมาชิกที่บันทึกไว้ | **(หลักฐานเสริม)** เป็นภาพรวมจากสาขา POS เดิม ไม่ใช่หลักฐานเฉพาะพื้นที่หรือการคาดการณ์ลูกค้า |
| **`PosCustomer` $\leftrightarrow$ `PosTransaction`** | **มี key relation ในฐานข้อมูล; ไม่ join ใน Integration** | ไม่เชื่อมสมาชิกกับใบเสร็จรายบุคคลในรายงาน | — | หลีกเลี่ยงการเปิดเผยพฤติกรรมซื้อรายบุคคล; วิเคราะห์ธุรกรรมเป็นภาพรวม |
| **`PosStore` $\leftrightarrow$ `PosTransaction`** | **เชิงรหัส (`store_code`)** | `PosStore.store_code = PosTransaction.store_code` (`"S3401"`) | ปี ค.ศ. 2025 | **(Insight เสริม)** กรองเฉพาะธุรกรรมที่เกิดในสาขาไฮเปอร์มาร์เก็ต จ.อุบลราชธานี |
| **`WeatherStation` $\leftrightarrow$ `WeatherDaily`** | **เชิงรหัส (ForeignKey `1:N`)** | `WeatherDaily.station_id` + unique `(station, obs_date)` | **1 ม.ค. – 31 ธ.ค. 2025** | เก็บค่าตรวจวัดรายวันต่อสถานี |
| **`WeatherDaily` $\leftrightarrow$ `PosTransaction`** | **ไม่ join ใน Integration** | ไม่มีการคำนวณความสัมพันธ์ระหว่างยอด POS กับสภาพอากาศ | — | ห้ามสรุปผลกระทบเชิงเหตุและผลจากรายงานนี้ |
| **`RealEstateListing` $\leftrightarrow$ `WeatherStation` / `WeatherDaily`** | **เชิงพื้นที่ (Nearest) แล้วสรุปวันที่สังเกตได้** | เลือกสถานีใกล้ listing ที่สุดด้วย Haversine และอ่านเฉพาะ `WeatherDaily` ของสถานีนั้น | ช่วงวันที่ที่มี records; ไม่เติมวันหรือค่าที่ขาด | **(บริบทพื้นที่)** แสดงค่าอากาศที่สังเกตได้ ไม่ใช่การพยากรณ์สภาพอากาศของหน้าร้าน |
| **`TrafficSensor` $\leftrightarrow$ `TrafficReading`** | **เชิงรหัส (ForeignKey `1:N`)** | `TrafficReading.sensor_id` + unique `(sensor, period_start)` | **1 ม.ค. – 31 ธ.ค. 2025** (`period_start = period_end - 1 ชม.` เวลาไทย `+07:00`) | เก็บปริมาณรถรายชั่วโมงแยกประเภท (`รถยนต์นั่ง`, `มอเตอร์ไซค์`, `รถใหญ่`) และความเร็วเฉลี่ย |
| **`TrafficReading` $\leftrightarrow$ `PosTransaction`** | **ไม่ join ใน Integration** | Traffic สรุปตามเวลาไทยจาก sensor ใกล้ทำเล; ไม่เทียบกับเวลาใบเสร็จ POS | — | ปริมาณรถเป็นบริบทจากจุดตรวจ ไม่ใช่ traffic หน้าร้านหรือความสัมพันธ์กับยอดขาย |
| **`RealEstateListing` $\leftrightarrow$ `TrafficSensor` / `TrafficReading`** | **เชิงพื้นที่และเวลา** | เลือก sensor ภายใน 2 กม. ด้วย Haversine; ใช้ `sensor_id` ดึง readings แล้วแสดงจำนวนและช่วงวันที่ครอบคลุม พร้อมสรุปตามชั่วโมงของวัน (ไม่แสดง metric รายวันทีละแถว) | ช่วงที่มี readings จริง | **(บริบทพื้นที่)** แสดงจำนวน/ค่าเฉลี่ยจากจุดตรวจและระยะทาง; ไม่ใช่จำนวนคนหรือรถผ่านหน้าร้าน |
| **`TelcoTower` $\leftrightarrow$ `TelcoFootfall`** | **เชิงรหัส (ForeignKey `1:N`)** | `TelcoFootfall.tower_id` + unique `(tower, hour_start)` | **1 ม.ค. – 31 ธ.ค. 2025** (แปลงจากไฟล์ UTC `.jsonl.gz` `2024-12-31..2025-12-31` เป็นเวลาไทย `+07:00`) | เก็บจำนวนผู้ใช้งานมือถือรายชั่วโมงต่อเสาสัญญาณ (`active_users` เป็น `NULL` เมื่อต่ำกว่า 20 คน) |
| **`RealEstateListing` $\leftrightarrow$ `TelcoTower` / `TelcoFootfall`** | **เชิงพื้นที่และเวลา** | เลือก tower ภายใน 2 กม. ด้วย Haversine; ใช้ `tower_id` ดึง readings แล้วแสดงจำนวนและช่วงวันที่ครอบคลุม พร้อมสรุปตามชั่วโมงของวัน (ไม่แสดง metric รายวันทีละแถว) | ช่วงที่มี readings จริง | **(บริบทพื้นที่)** `active_users = NULL` ยังคง unknown/ซ่อน; ไม่ใช่จำนวนคนเดินผ่านหรือผู้ซื้อหน้าร้าน |
| **`PosStore` $\leftrightarrow$ `RegistryEstablishment`** | **เชิงรหัส (`registry_branch_no` = `branch_no`)** | เปรียบเทียบเลขสาขาเท่านั้น; ไม่ยืนยันด้วยเลขทะเบียนนิติบุคคลและอาจไม่ unique | ข้อมูลทะเบียนที่บันทึกไว้ | **(หลักฐานเสริม)** แสดงจำนวน branch-number matches พร้อมคำเตือน; ห้ามถือเป็นการยืนยันอัตลักษณ์สาขา |
| **`RealEstateListing` $\leftrightarrow$ `RegistryEstablishment`** | **เชิงพื้นที่ (Spatial Radius)** | Haversine ภายใน 2 กม.; แยกสถานะกิจการและจัดหมวดจาก TSIC/คำอธิบายแบบ provisional | ใช้วันที่/สถานะตามทะเบียนที่บันทึกไว้ | **(หลักฐานเสริม)** แสดงกิจการใกล้เคียงและฐานการจำแนก; ต้องตรวจทาน mapping และทะเบียนอาจไม่ครอบคลุมกิจการนอกระบบ |
| **`RegistryHoliday` $\leftrightarrow$ `PosTransaction`** | **เชิงเวลา (วันในเวลาไทย)** | เทียบ `holiday_date` กับวันที่ของ POS transaction หลังแปลงเป็น `Asia/Bangkok`; แยกวันหยุด/กิจกรรมจากวันอื่น | ปี ค.ศ. 2025 | **(หลักฐานเสริม)** สรุปจำนวนบิลตามวันหยุด/กิจกรรม; ไม่ join กับ Traffic หรือ Telco |
| **`Village` $\leftrightarrow$ `HospitalPatient`** | **ไม่ใช้ใน Integration** | ไม่มีการโหลด/เชื่อม `patient_id`, `person_key`, `village_code` หรือ insurance data | — | ข้อมูลผู้ป่วยและสิทธิการรักษาอยู่นอกขอบเขตการวิเคราะห์ทำเล |
| **`WeatherDaily` $\leftrightarrow$ `HospitalEncounter`** | **ไม่ใช้ใน Integration** | ไม่มีการโหลดหรือเชื่อม `HospitalEncounter` กับสภาพอากาศ | — | ไม่มีการวิเคราะห์โรคหรืออนุมานความสัมพันธ์ด้านสุขภาพในรายงานทำเล |
| **`RealEstateListing` $\leftrightarrow$ `HospitalOrganization`** | **เชิงพื้นที่ (Nearest / Radius)** | คำนวณระยะถึงองค์กรที่ใกล้ที่สุด จำนวนองค์กรภายใน 2 กม. และจำนวนเตียงขององค์กรที่ใกล้ที่สุด | ข้อมูลสถานพยาบาลที่บันทึกไว้ | **(บริบทพื้นที่เท่านั้น)** ไม่ใช้ข้อมูลผู้ป่วยหรือ Encounter |
| **`RealEstateListing` $\leftrightarrow$ `FireStation` / `FireIncident`** | **เชิงพื้นที่และเวลา** | แสดงสถานีดับเพลิงที่ใกล้ที่สุดและเหตุที่ไม่ซ้ำภายใน 2 กม.; ยุบรายงานซ้ำด้วย `cluster_primary_id` | วันเหตุแปลงเป็นเวลาไทย; ช่วงตาม records | **(บริบทความเสี่ยง)** ไม่ใช่การประเมินความปลอดภัยอาคารหรือการรับประกัน response time |
| **`FireIncident` $\leftrightarrow$ `WeatherDaily` / `HospitalEncounter`** | **ไม่ join ใน Integration** | เหตุไฟไหม้และอากาศแสดงเป็นหลักฐานคนละชุด; `HospitalEncounter` ไม่ถูกโหลด | — | ไม่สรุปความสัมพันธ์เชิงเหตุและผลระหว่างไฟไหม้ อากาศ และสุขภาพ |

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
4. **แยก baseline ออกจากหลักฐานเชิงธุรกิจ:**
   - ลำดับ baseline ใช้เฉพาะ `พนักงานเป้าหมาย (ถ่วงน้ำหนัก) + ประชากรหมู่บ้านเป้าหมาย`; หลักฐาน POS และ service อื่นแสดงแยก ไม่บวกเข้าคะแนน และไม่มีคะแนนรวมธุรกิจ
   - POS transactions สรุปจากสาขาที่มีอยู่ในปี 2025; ไม่มีการเชื่อมใบเสร็จกับ SKU หรือสมาชิกแบบรายบุคคล จึงห้ามอ้างยอดขายรายหมวดหรือพยากรณ์ยอดร้านใหม่
