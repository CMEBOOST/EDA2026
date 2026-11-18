# แผนงานโปรเจกต์บูรณาการข้อมูลกลุ่ม 4

## 1. เข้าใจโจทย์

### เป้าหมาย

เลือกร้านเช่าที่เหมาะสมที่สุดสำหรับร้านสินค้านำเข้าและอาหารพรีเมียมในจังหวัดอุบลราชธานี โดยพิจารณาจากจำนวนลูกค้าเป้าหมายในรัศมี 2 กิโลเมตรรอบห้องเช่า

### เกณฑ์ลูกค้าเป้าหมาย

```text
ลูกค้าเป้าหมาย =
จำนวนพนักงานที่มีเงินเดือนตั้งแต่ 35,000 บาท
และสถานที่ทำงานอยู่ในรัศมี 2 กม.
+
จำนวนประชากรของหมู่บ้านที่มีรายได้เฉลี่ยต่อคน
ตั้งแต่ 100,000 บาทต่อปี และอยู่ในรัศมี 2 กม.
```

- ใช้ข้อมูลหมู่บ้านปี 2568 เป็นหลัก
- หากไม่มีข้อมูลปี 2568 ให้ใช้ปี 2567
- จำนวนพนักงานต้องประมาณจาก `sample_weight`
- ต้องจัดอันดับห้องเช่าทั้ง 7 ห้อง
- ต้องเลือกห้องที่มีค่าลูกค้าเป้าหมายสูงสุด

### ข้อมูลห้องเช่า

ดึงจาก `realestate` service:

- รหัสประกาศ
- ค่าเช่า
- พื้นที่ใช้สอย
- พิกัดละติจูด/ลองจิจูด
- รายละเอียดประกาศที่เกี่ยวข้อง

### ผลงานที่ต้องส่ง

1. ตารางจัดอันดับห้องเช่าทั้ง 7 ห้อง
2. ค่าลูกค้าเป้าหมายของทุกห้องและห้องที่เลือก
3. แผนผังการเชื่อมข้อมูล
4. โค้ดดึงข้อมูลจากทุกแหล่งและรวมข้อมูล
5. กราฟสำรวจข้อมูลอย่างน้อย 3 ภาพ
6. ปัญหาคุณภาพข้อมูลและวิธีจัดการ

## 2. สถาปัตยกรรมที่เลือกใช้

เลือกใช้ Django เป็น Backend framework, Tailwind CSS สำหรับออกแบบหน้าเว็บ,
`uv` สำหรับจัดการ package และ Python environment และ `httpx` สำหรับเรียก API ภายนอก

ใช้ Django project เดียว และแยก Django app ตามหน้าที่:

```text
group4/
├─ manage.py
├─ config/                 # ตั้งค่าและ URL หลักของ Django
├─ core/                   # shared infrastructure ของทุก app
│  ├─ http_client.py       # จุดกลางสำหรับเรียก external API ด้วย httpx
│  ├─ exceptions.py        # exception กลางของระบบ
│  └─ schemas/             # Pydantic schemas ของข้อมูลกลาง
│     ├─ realestate.py
│     ├─ labor.py
│     ├─ villages.py
│     └─ integration.py
├─ apps/
│  ├─ realestate/          # ดึงและ scrape ประกาศ HTML
│  ├─ pos/                 # ดึงข้อมูลยอดขายหน้าร้าน
│  ├─ registry/            # ดึงข้อมูลทะเบียน/ข้อมูลพื้นที่
│  ├─ weather/             # ดึงข้อมูลสภาพอากาศ
│  ├─ telco/               # ดึงไฟล์การใช้งานโทรคมนาคม
│  ├─ traffic/             # ดึงข้อมูลจราจร
│  ├─ labor/               # ดึงข้อมูลนายจ้างและลูกจ้าง
│  ├─ fire/                # ดึงข้อมูลเหตุเพลิงไหม้
│  ├─ villages/            # ดึงข้อมูล จปฐ. จาก Excel
│  ├─ hospital/            # ดึงข้อมูล FHIR
│  ├─ exports/             # รองรับการดาวน์โหลดข้อมูลจำนวนมาก
│  └─ integration/         # รวมข้อมูลและคำนวณผลลัพธ์
├─ templates/              # HTML templates
├─ static/                 # ไฟล์ static และ Tailwind CSS
├─ pyproject.toml          # project metadata และ Python dependencies
├─ uv.lock                 # lockfile ของ uv
├─ package.json            # dependencies และคำสั่ง Tailwind
└─ plan.md
```

### บทบาทของแต่ละส่วน

- **Django**: จัดการ routing, views, service clients, parsing, การรวมข้อมูล และส่งข้อมูลเข้า templates
- **Django apps**: แยกความรับผิดชอบตาม service เพื่อให้โค้ดดูแลและทดสอบได้ง่าย
- **Integration app**: เชื่อมข้อมูลจากหลาย service คำนวณระยะทาง จัดอันดับ และเลือกห้องเช่า
- **Tailwind CSS**: จัดรูปแบบหน้าแสดงผล ตาราง การ์ด กราฟ และสถานะการดึงข้อมูล
- **uv**: สร้างและจัดการ Python environment, ติดตั้ง package และ lock dependencies
- **httpx**: เรียก API ภายนอกแบบ sync/async พร้อม timeout, headers และการจัดการ response
- **BeautifulSoup**: scrape และแยกข้อมูลจาก HTML ของ service ที่คืนค่าเป็นหน้าเว็บ
- **Shared HTTP client**: ให้ทุก app เรียก `httpx` ผ่าน `core/http_client.py` จุดเดียวกัน เพื่อควบคุม timeout, error handling, logging และ retry ให้เป็นมาตรฐานเดียวกัน
- **Pydantic**: ตรวจ schema, type, ช่วงค่าพิกัด และ normalize ข้อมูลหลัง parse ก่อนส่งเข้า `integration`
- **Environment variables**: เก็บ API key, username, password, client ID และ client secret

### การเรียก API ผ่าน shared HTTP client

แต่ละ app จะเก็บ endpoint และ authentication ของตัวเองไว้ใน `services.py`
แต่จะไม่สร้าง `httpx.Client` หรือเรียก `httpx` โดยตรงซ้ำกัน ให้เรียกผ่าน
`core.http_client.ApiClient`:

```text
app.services
  → core.http_client.ApiClient
  → httpx
  → external service
```

`ApiClient` จะรับผิดชอบร่วมกันเรื่อง:

- base URL และการประกอบ path
- timeout ของ request
- headers และ query parameters
- การตรวจ status code
- การแปลง HTTP error เป็น exception กลาง
- retry เฉพาะกรณีที่เหมาะสมกับ service

### การตรวจข้อมูลด้วย Pydantic

ข้อมูลจาก external service จะผ่านลำดับการทำงานดังนี้:

```text
httpx response
  → app parser
  → Pydantic schema
  → normalized data
  → integration
  → template
```

Pydantic จะใช้ตรวจข้อมูลที่มี schema สำคัญ เช่น:

- พิกัดและข้อมูลห้องเช่า
- ข้อมูลแรงงานและ `sample_weight`
- ข้อมูลหมู่บ้าน รายได้ ประชากร และปีข้อมูล
- ผลรวมและอันดับจาก integration

การตั้งค่าและ credential จะใช้ `pydantic-settings` อ่านจาก environment
โดยไม่ส่งค่าลับไปยัง browser หรือ template

ภายในแต่ละ app จะแยกหน้าที่ดังนี้:

```text
app/
├─ services.py       # เรียก service ต้นทาง
├─ parsers.py        # parse และ validate response
├─ views.py          # รับ request และ render template
├─ urls.py           # path ของ app
└─ templates/app/    # หน้า HTML ของ app
```

จะเริ่มพัฒนา app ที่จำเป็นต่อเกณฑ์การตัดสินก่อน ได้แก่ `realestate`, `labor`, `villages` และ `integration` จากนั้นจึงเพิ่ม app อื่นเมื่อยืนยันแล้วว่าต้องใช้ในคำตอบ

## 3. แผนการทำงาน

### Phase 1: สำรวจโจทย์และ API

- [ ] บันทึก endpoint ของแต่ละ service จากคู่มือ
- [x] ตรวจ authentication ของแต่ละ service
- [ ] ตรวจรูปแบบ response และ pagination
- [ ] ตรวจ schema, field ที่ใช้เชื่อมข้อมูล และช่วงเวลาของข้อมูล
- [x] กำหนดตัวแปร environment สำหรับ URL และ credential
- [ ] ห้ามฝัง API key, password หรือ token ใน source code และ HTML

### Phase 2: เตรียม Django project

- [x] สร้าง Python environment และ project ด้วย `uv`
- [x] เพิ่ม Django, `httpx`, `pydantic` และ `pydantic-settings` ผ่าน `uv`
- [x] สร้างและตรวจสอบ `uv.lock`
- [ ] สร้าง `core/http_client.py` และ exception กลาง
- [ ] สร้าง `core/schemas/` สำหรับ normalized data
- [x] ตั้งค่า `settings.py`, environment variables และ template
- [x] ตั้งค่า URL หลัก
- [x] สร้าง base layout สำหรับหน้า HTML
- [ ] เพิ่ม dependency สำหรับ HTML, JSON, XML และ Excel ตามที่จำเป็น
- [x] ตั้งค่า Tailwind CSS และคำสั่ง build สำหรับ static assets

### Phase 3: สร้าง app ดึงข้อมูลแยกตาม service

ทุก app จะใช้รูปแบบใกล้เคียงกัน:

```text
app/
├─ services.py       # เรียก service ต้นทางและแปลง response
├─ views.py          # รับ request และ render หน้า
├─ urls.py           # path ของ app
├─ parsers.py        # parse/validate รูปแบบข้อมูล ถ้าซับซ้อน
└─ templates/app/
```

การเรียก service ภายนอกจะใช้ `core.http_client.ApiClient` เป็นมาตรฐานเดียวกัน
โดย app จะส่งเฉพาะ path, headers และ parameters ที่จำเป็น:

```python
client = ApiClient(
    base_url=settings.SERVICE_BASE_URL,
    headers=service_headers,
)

response = client.get(
    "/resource",
    params=query_params,
)
```

- [ ] ให้ทุก app ใช้ shared `ApiClient` แทนการเรียก `httpx` โดยตรง
- [ ] กำหนด timeout ให้ทุก request
- [ ] ตรวจ status code และ content type ก่อน parse
- [ ] จัดการ pagination ตามข้อจำกัดของแต่ละ service
- [ ] แยก authentication ของแต่ละ service ออกจาก parser
- [ ] ให้ parser ส่งข้อมูลเข้า Pydantic schema ก่อนเข้า business logic
- [ ] ตรวจ type, ค่าขาดหาย, หน่วย และช่วงค่าของข้อมูลด้วย Pydantic
- [ ] ไม่ส่ง credential ต่อไปยัง browser

#### Service ที่เกี่ยวข้องโดยตรงกับคำตอบ

- [ ] `realestate`: เรียก HTML และใช้ `BeautifulSoup` แยก DOM, scrape หลายหน้า และดึงประกาศทั้ง 7 รายการ
- [ ] `labor`: เรียก JSON, flatten `workers`, กรองเงินเดือน และใช้ `sample_weight`
- [ ] `villages`: ดาวน์โหลด Excel, อ่าน sheet ปี 2568 และ fallback ปี 2567
- [ ] `registry`: ตรวจว่าจำเป็นสำหรับรหัสพื้นที่หรือการเชื่อมตำแหน่งหรือไม่

#### Service อื่นตามขอบเขตโจทย์

- [ ] `pos`
- [ ] `weather`
- [ ] `telco`
- [ ] `traffic`
- [ ] `fire`
- [ ] `hospital`
- [ ] `exports`

แต่ละ service จะมีหน้าแสดงข้อมูลดิบ/ข้อมูลที่ parse แล้ว เพื่อเป็นหลักฐานว่าเรียกใช้งานได้:

```text
/services/realestate/
/services/labor/
/services/villages/
/services/registry/
...
```

### Phase 4: กำหนดรูปแบบข้อมูลกลาง

แปลงข้อมูลจากแต่ละ service ให้เป็นโครงสร้างกลางก่อนรวมข้อมูล:

```python
Listing(
    id,
    title,
    rent,
    area,
    latitude,
    longitude,
)

WorkerLocation(
    latitude,
    longitude,
    salary,
    sample_weight,
)

Village(
    name,
    latitude,
    longitude,
    population,
    average_income_per_person,
    year,
)
```

- [ ] กำหนดชนิดข้อมูลและหน่วยให้ชัดเจน
- [ ] แปลงวันที่ พ.ศ. เป็นรูปแบบมาตรฐาน
- [ ] จัดการค่าขาดหายและค่าพิเศษของแต่ละ service
- [ ] ตรวจพิกัดที่ผิดรูปแบบหรืออยู่นอกพื้นที่
- [ ] เก็บแหล่งที่มาและปีของข้อมูลทุกแถว

### Phase 5: รวมข้อมูลเชิงพื้นที่

- [ ] สร้างฟังก์ชันคำนวณระยะทางระหว่างพิกัด
- [ ] ใช้ระยะทางแบบ Haversine หรือเครื่องมือ GIS ที่เหมาะสม
- [ ] เลือก worker ที่อยู่ในรัศมีไม่เกิน 2 กม. จากแต่ละห้อง
- [ ] เลือก village ที่อยู่ในรัศมีไม่เกิน 2 กม. จากแต่ละห้อง
- [ ] ป้องกันการนับข้อมูลซ้ำ
- [ ] ตรวจว่าพิกัดใช้ระบบเดียวกันก่อนคำนวณ

### Phase 6: คำนวณและจัดอันดับ

- [ ] กรอง worker ที่เงินเดือนตั้งแต่ 35,000 บาท
- [ ] คำนวณจำนวนพนักงานประมาณการด้วย `sample_weight`
- [ ] กรอง village ที่รายได้เฉลี่ยต่อคนตั้งแต่ 100,000 บาทต่อปี
- [ ] รวมประชากร village ที่ผ่านเกณฑ์
- [ ] รวมสองส่วนเป็น `target_customers`
- [ ] จัดอันดับห้องเช่าจาก `target_customers` มากไปน้อย
- [ ] แสดงห้องที่ได้อันดับหนึ่ง

### Phase 7: สร้างหน้าแสดงผล

- [ ] หน้าแสดงโจทย์และวิธีคำนวณ
- [ ] หน้าแยกของแต่ละ service
- [ ] หน้าตารางข้อมูลห้องเช่าทั้ง 7 ห้อง
- [ ] หน้าผลลัพธ์และอันดับ
- [ ] แสดงจำนวน worker, จำนวน village และค่ารวมที่ใช้คำนวณ
- [ ] แสดงแหล่งที่มา ปีข้อมูล และสถานะการดึงข้อมูล
- [ ] แสดงข้อความผิดพลาดที่เข้าใจได้เมื่อ service ต้นทางใช้งานไม่ได้

### Phase 8: กราฟและรายงานคุณภาพข้อมูล

- [ ] กราฟจัดอันดับลูกค้าเป้าหมายรายห้อง
- [ ] กราฟเปรียบเทียบ worker กับประชากร village
- [ ] แผนที่หรือ scatter plot แสดงห้องเช่าและข้อมูลภายในรัศมี 2 กม.
- [ ] บันทึกปัญหา pagination, rate limit, ค่าขาดหาย, encoding และปีข้อมูล
- [ ] ระบุวิธีจัดการปัญหาแต่ละรายการ

### Phase 9: ทดสอบและตรวจสอบ

- [ ] ทดสอบ parser ของแต่ละ service ด้วย response จริง/ตัวอย่างที่บันทึกไว้
- [ ] ทดสอบการส่ง authentication
- [ ] ทดสอบ pagination และ fallback ปีข้อมูล
- [ ] ทดสอบการคำนวณระยะทางด้วยกรณีตัวอย่าง
- [ ] ทดสอบกรณี service ตอบ error หรือ timeout
- [ ] ตรวจว่าผลลัพธ์มีครบทั้ง 7 ห้อง
- [ ] ตรวจว่าไม่มี credential ใน source, template หรือ response ที่ส่งให้ browser

### URL ที่คาดว่าจะมี

```text
/                         หน้าเริ่มต้นและคำอธิบายโจทย์
/services/realestate/     ข้อมูลประกาศห้องเช่า
/services/labor/          ข้อมูลแรงงาน
/services/villages/       ข้อมูลหมู่บ้าน
/services/registry/       ข้อมูลทะเบียน/พื้นที่
/services/<service>/      หน้าแสดงผลของ service อื่น
/integration/             รายละเอียดการรวมข้อมูล
/result/                  ตารางจัดอันดับและห้องที่เลือก
```

### แนวทางการออกแบบหน้าเว็บ

ออกแบบเป็น dashboard สำหรับสำรวจข้อมูล โดยใช้ layout หลักแบบ sidebar:

```text
┌─────────────────────────────────────────────────────────────┐
│ Header: ชื่อโปรเจกต์ / สถานะการดึงข้อมูล / ปุ่ม refresh      │
├───────────────┬─────────────────────────────────────────────┤
│ Sidebar       │ Main content                                │
│               │                                               │
│ ภาพรวม        │ ชื่อหน้าและคำอธิบาย                          │
│ โจทย์         │ ตาราง / การ์ด / กราฟ / ผลลัพธ์                │
│ Services      │                                               │
│  - realestate │                                               │
│  - labor      │                                               │
│  - villages   │                                               │
│  - ...        │                                               │
│ ผลการวิเคราะห์ │                                               │
└───────────────┴─────────────────────────────────────────────┘
```

#### โครงสร้างการนำทาง

- **ภาพรวม**: สรุปสถานะข้อมูล จำนวน service และลิงก์ไปยังหน้าสำคัญ
- **โจทย์**: แสดงโจทย์ เกณฑ์การตัดสิน และสูตรคำนวณ
- **Services**: แสดง service แต่ละตัวใน sidebar และเปิดหน้าข้อมูลของ service นั้น
- **ผลการวิเคราะห์**: แสดงตารางจัดอันดับ กราฟ และห้องที่ได้รับเลือก
- ใช้ active state ใน sidebar เพื่อบอกว่ากำลังอยู่หน้าใด
- บนหน้าจอขนาดเล็กให้ sidebar ยุบเป็นปุ่ม menu/drawer

#### หน้าของแต่ละ service

ทุกหน้า service ใช้รูปแบบเดียวกัน:

1. ชื่อ service และคำอธิบายหน้าที่
2. สถานะการเชื่อมต่อและเวลาที่ดึงข้อมูลล่าสุด
3. สรุปจำนวนข้อมูลและ metadata ที่สำคัญ
4. ตารางข้อมูลที่ parse และ normalize แล้ว
5. ปัญหาคุณภาพข้อมูลหรือข้อความผิดพลาดที่พบ
6. ลิงก์ไปยัง endpoint/รายละเอียดที่เกี่ยวข้อง โดยไม่แสดง credential

#### หน้าผลการวิเคราะห์

หน้า `/result/` ควรประกอบด้วย:

- การ์ดห้องที่ได้รับเลือกและค่า `target_customers`
- ตารางจัดอันดับห้องเช่าทั้ง 7 ห้อง
- ตัวเลขแยกส่วน: จำนวนพนักงานประมาณการและประชากรหมู่บ้าน
- กราฟอย่างน้อย 3 ภาพ
- แผนที่หรือ scatter plot แสดงห้องเช่าและข้อมูลในรัศมี 2 กม.
- กล่องอธิบายวิธีคำนวณ แหล่งข้อมูล และปีข้อมูล

#### แนวทางการใช้ Tailwind CSS

- สร้าง `base.html` เป็น layout กลาง
- สร้าง component ที่ใช้ซ้ำ เช่น sidebar, card, table, badge และ alert
- ใช้สีแยกสถานะ เช่น สำเร็จ, กำลังดึงข้อมูล, เตือน และผิดพลาด
- ตารางต้องรองรับการเลื่อนแนวนอนบนหน้าจอขนาดเล็ก
- ไม่ใส่ API key หรือข้อมูลลับลงใน HTML/JavaScript

#### โครงสร้าง template ที่เกี่ยวข้อง

```text
templates/
├─ base.html
├─ components/
│  ├─ sidebar.html
│  ├─ status_badge.html
│  ├─ data_table.html
│  └─ alert.html
└─ pages/
   ├─ home.html
   ├─ brief.html
   └─ result.html

apps/<service>/templates/<service>/
└─ index.html
```

### หลักการตัดสินใจ

- แยกการเรียก API ออกจากการแสดงผล
- เก็บ credential ใน environment variable เท่านั้น
- เก็บ logic การ parse ไว้ใน app ของ service นั้น
- ให้ `integration` เป็นเจ้าของ logic การเชื่อมและคำนวณ
- ใช้ข้อมูลจริงจาก response ไม่ hard-code ผลลัพธ์
- บันทึกข้อผิดพลาดอย่างชัดเจน ไม่คืนค่าปลอมเมื่อ service ล้มเหลว
- ตรวจสอบผลลัพธ์กับจำนวนรายการและเงื่อนไขในโจทย์ก่อนสรุป
