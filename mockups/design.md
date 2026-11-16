# Atlas Location Intelligence — Design Direction

## 1. Product direction

แดชบอร์ดสำหรับวิเคราะห์ทำเลร้านสินค้านำเข้าและอาหารพรีเมียมในจังหวัดอุบลราชธานี โดยช่วยให้ผู้ใช้:

- เห็นภาพรวมของโครงการอย่างรวดเร็ว
- เปรียบเทียบห้องเช่าทั้ง 7 รายการ
- เข้าใจเหตุผลของห้องที่ได้รับการแนะนำ
- ตรวจสอบแหล่งข้อมูลและคุณภาพข้อมูล
- ส่งออกผลการวิเคราะห์เพื่อใช้นำเสนอ

แนวทางหลักคือ **Corporate Navy + Slate + Soft Glass** ให้ความรู้สึกเป็นทางการ น่าเชื่อถือ และเหมาะกับผลิตภัณฑ์ด้าน data intelligence

> **หมายเหตุ:** เอกสารและ mock-up นี้เป็นการออกแบบเบื้องต้นเพื่อสื่อแนวทาง UX/UI เท่านั้น รายละเอียดอาจมีการเปลี่ยนแปลงในอนาคต และการพัฒนาจริงอาจไม่เหมือน mock-up ทุกประการ โดยขึ้นอยู่กับข้อจำกัดของระบบ ข้อมูลจริง และ feedback จากผู้ใช้งาน

## 2. Data context และลำดับการทำงาน

อ้างอิงบริบทจาก [sim-keys API guide](https://sim-keys.zephyr-dssi.dev/docs): โปรเจกต์มีหลาย service ที่เลียนแบบระบบต่างหน่วยงาน แต่ไม่ใช่ทุก service ที่ต้องถูกนำมาใช้คำนวณเกณฑ์เลือกห้องเช่าโดยตรง

### ลำดับการดึงและเชื่อมข้อมูล

1. **Real estate เป็นจุดตั้งต้น**
   - Scrape ประกาศของกลุ่มตัวเองให้ครบ 7 ห้อง
   - เก็บรหัสประกาศ, ค่าเช่า, พื้นที่ และพิกัด
   - พิกัดของห้องเช่าเป็น anchor สำหรับการคำนวณระยะทาง
2. **Labor เป็นข้อมูลฝั่งคนทำงาน**
   - ดึงข้อมูลนายจ้าง/ลูกจ้าง
   - Flatten ข้อมูล `workers`
   - กรองเงินเดือนตั้งแต่ 35,000 บาท
   - ถ่วงจำนวนด้วย `sample_weight`
   - นับเฉพาะสถานที่ทำงานในรัศมี 2 กม. จากแต่ละห้อง
3. **Villages เป็นข้อมูลฝั่งผู้อยู่อาศัย**
   - อ่านข้อมูล จปฐ. จาก Excel
   - ใช้ปี 2568 ก่อน และ fallback เป็นปี 2567 เมื่อไม่มีข้อมูล
   - กรองรายได้เฉลี่ยต่อคนตั้งแต่ 100,000 บาทต่อปี
   - รวมประชากรหมู่บ้านในรัศมี 2 กม.
4. **Registry ใช้เป็นข้อมูลช่วยระบุพื้นที่/เชื่อมข้อมูลเมื่อจำเป็น**
   - รองรับการตรวจชื่อพื้นที่ รหัสพื้นที่ หรือข้อมูลทะเบียน
   - ไม่ควรแสดงเป็นตัวแปรหลักของคะแนน หากยังไม่ได้ใช้ในสูตร
5. **Integration เป็นเจ้าของการคำนวณ**
   - Normalize schema จากทุก parser
   - คำนวณระยะทางด้วย Haversine
   - รวมค่า `target_workers + target_villagers`
   - จัดอันดับห้องเช่าทั้ง 7 รายการและเลือกค่าที่สูงสุด
6. **Exports ใช้เมื่อข้อมูลมีปริมาณมาก**
   - เป็นช่องทางส่งออกแบบ asynchronous ไม่ใช่ data source ใหม่
   - สถานะควรแสดงเป็น job status แยกจาก service data

### Service ที่เป็นบริบทเสริม

`pos`, `weather`, `telco`, `traffic`, `fire` และ `hospital` เป็น service ที่มีอยู่ในชุด API สำหรับงานบูรณาการข้อมูล แต่ควรนำมาใช้ใน ranking หรือ dashboard หลักต่อเมื่อมีเหตุผลทางธุรกิจและมีการกำหนดสูตรรองรับอย่างชัดเจน มิฉะนั้นให้แสดงเป็น **optional context / future analysis** เพื่อไม่ทำให้ผู้ใช้เข้าใจว่าคะแนนหลักพึ่งพาข้อมูลเหล่านี้

### ลำดับการนำเสนอใน dashboard

ลำดับการคำนวณกับลำดับการอ่านหน้าจอไม่จำเป็นต้องเหมือนกัน:

1. แสดงผลสรุปและห้องที่แนะนำก่อน เพื่อรองรับการตัดสินใจ
2. แสดง ranking และค่าที่ใช้ตัดสินของห้องทั้ง 7 รายการ
3. แสดงหลักฐานเชิงพื้นที่ เช่น แผนที่และรัศมี 2 กม.
4. แสดง breakdown ของ `labor` และ `villages` ที่รวมเป็นคะแนน
5. แสดง data lineage, service status และคุณภาพข้อมูล
6. แสดง service เสริมและ export job ในพื้นที่แยก ไม่ปะปนกับคะแนนหลัก

### สถานะที่ต้องรองรับเมื่อ implement จริง

- Loading: แสดงระหว่าง scrape, normalize หรือ integration run โดยไม่ใช้ตัวเลขเก่าเป็นผลลัพธ์ใหม่
- Empty: แสดงเมื่อไม่พบแรงงานหรือหมู่บ้านในรัศมี 2 กม.
- Error: แสดง service ที่ล้มเหลว, สาเหตุที่อ่านได้ และเวลาที่เกิดปัญหา
- Fallback: ระบุชัดเมื่อ villages ใช้ปี 2567 แทนปี 2568
- Mock data: ตัวเลขใน mock-up ต้องติดป้ายจนกว่าจะเชื่อมผลจาก backend จริง

## 3. Visual language

### Mood

- Professional
- Trustworthy
- Calm
- Data-driven
- Clean แต่ไม่แข็งจนเกินไป

### Color palette

| Role | Color | Usage |
| --- | --- | --- |
| Primary Navy | `#172B3A` | Sidebar, headings, primary action |
| Navy Light | `#2A4359` | Sidebar hover และ active state |
| Background | `#F4F6F8` | พื้นที่หลักของ dashboard |
| Slate Text | `#687887` | Secondary text, labels, metadata |
| Blue Accent | `#3F6F9F` | Charts, links, data indicators |
| Soft Blue | `#6D8FB3` | Brand mark และ supporting accent |
| Success | `#5E9271` | สถานะสำเร็จและข้อมูลพร้อมใช้งาน |
| Gold | `#A77C4A` | ใช้เป็น accent เล็กน้อยกับ metric ที่สำคัญ |

### Typography

- Font: **IBM Plex Sans Thai**
- Google Fonts weights: 400, 500, 600, 700
- Heading: ใช้น้ำหนัก 600–700 และระยะตัวอักษรแบบกระชับ
- Body: ใช้น้ำหนัก 400 พร้อม line-height ที่อ่านง่าย
- Metadata / label: ใช้ขนาดเล็กและสี Slate เพื่อสร้างลำดับชั้น

## 4. Layout

### Desktop

- Fixed sidebar กว้างประมาณ 246px
- Topbar แบบ sticky สำหรับ breadcrumb, sync status และ user profile
- Main content จำกัดความกว้างเพื่อไม่ให้ข้อมูลกระจายเกินไป
- ใช้ grid spacing 14–16px ระหว่าง card
- ลำดับข้อมูล:
  1. Page title และ analysis context
  2. KPI summary
  3. Recommendation + ranking
  4. Map และ breakdown ของสูตรคะแนน
  5. Data lineage, service status และ quality score
  6. Optional context และ export jobs

### Responsive

- Tablet: sidebar ย่อ, KPI เปลี่ยนเป็น 2 คอลัมน์ และ content หลักเรียงลง
- Mobile: sidebar เปลี่ยนเป็น slide-in drawer
- Mobile topbar แสดงเฉพาะชื่อพื้นที่, menu button, notification และ avatar
- KPI ใช้ 2 คอลัมน์
- Action buttons ใช้ 2 คอลัมน์
- Recommendation card ยุบรายละเอียดและ score ให้เหมาะกับพื้นที่
- Ranking table คงรูปแบบตารางและเลื่อนแนวนอนได้ เพื่อไม่ลดความครบถ้วนของข้อมูล
- Charts และ supporting cards เรียงเป็น 1 คอลัมน์

## 5. Core components

### Sidebar

- ใช้ Navy เป็นพื้นหลัก
- Active navigation ใช้ Navy Light พร้อมเส้น accent ด้านซ้าย
- โครงสร้างแบ่งเป็น Project identity, Workspace navigation, Data services, Supporting services และ Project
- Data services ใช้รายการ service แบบเรียบง่าย ไม่มีเส้นเชื่อมหรือ container ซ้อน เพื่อให้สแกนและใช้งานได้เร็ว
- Workspace และ Project ใช้ navigation item pattern เดียวกัน โดย active state ของ workspace เป็นจุดนำทางหลัก
- Sidebar ใช้ความกว้าง desktop ประมาณ 274px เพื่อให้ชื่อ service และบทบาทอ่านได้โดยไม่ตัดข้อความ
- แบ่ง service เป็น 2 กลุ่ม:
  - **Core analysis:** `realestate`, `labor`, `villages`, `integration`
  - **Supporting services:** `pos`, `registry`, `weather`, `telco`, `traffic`, `fire`, `hospital`, `exports`
- แต่ละ service แสดงชื่อ, บทบาท/ข้อมูลสั้น ๆ และสถานะการเชื่อมต่อ
- แยกสถานะ “เชื่อมต่อแล้ว” ออกจาก “ใช้ในคะแนน” ด้วยข้อความกำกับในแต่ละ service
- Core service ใช้สถานะพร้อมใช้งานสีเขียว ส่วน supporting service ใช้สถานะเสริมสีทองและระบุว่าไม่อยู่ในคะแนนหลัก
- Supporting services อยู่ในกลุ่ม collapsible เพื่อให้ core flow เด่นกว่าและลดความยาวของ sidebar
- Header ของกลุ่มแสดงจำนวน service, สถานะว่าเป็นข้อมูลเสริม และ chevron ที่บอกทิศทางการเปิด/ปิด
- Core service ใช้ active row, icon tile, label และ status dot เพื่อสร้างลำดับความสำคัญที่อ่านได้ในครั้งเดียว
- Supporting service ใช้หัวข้อย่อพร้อม count badge และเปิด/ปิดรายการได้ เพื่อลดความหนาแน่นของ sidebar
- Desktop เปิดกลุ่มไว้เพื่อให้เห็น service ที่มีอยู่ ส่วน mobile ปิดไว้เป็นค่าเริ่มต้นเพื่อลดความสูงของ drawer
- การเปิด/ปิดต้องใช้ได้ด้วย mouse, keyboard และมี focus state ที่ชัดเจน
- แบ่งเมนูเป็น Workspace, Core analysis, Supporting services และ Project
- Mobile ใช้ drawer พร้อม backdrop

### Topbar

- เป็น soft glass surface แบบ sticky
- แสดงพื้นที่วิเคราะห์และสถานะการอัปเดตที่มาจากระบบจริง
- ใช้ green status dot เพื่อสื่อว่า data pipeline พร้อมใช้งาน
- ไม่แสดง notification หรือ action ที่ยังไม่มี data source และ implementation รองรับ

### KPI cards

- แสดงค่าที่ผู้ใช้ต้องเห็นทันที:
  - จำนวนห้องเช่าที่วิเคราะห์
  - ลูกค้าเป้าหมายรวม
  - ค่าเฉลี่ยต่อทำเล
  - คุณภาพข้อมูล
- ใช้ icon container ขนาดเล็กและ trend label
- มี hover elevation เล็กน้อย ไม่ใช้ animation ที่รบกวนการอ่าน

### Recommendation card

- เป็น visual focal point ของหน้า
- ใช้พื้นผิว blue glass ที่สว่างกว่าส่วนอื่น
- แสดงห้องที่แนะนำ, เหตุผล, score และข้อมูลประกอบ
- Score อยู่ในวงกลมเพื่อให้สแกนค่าได้เร็ว
- แสดง score breakdown แยก `labor` และ `villages` เพื่ออธิบายที่มาของคะแนนรวม

### Ranking table

- แสดงอันดับ, รหัสประกาศ, ประเภท, ค่าเช่า, พื้นที่, ลูกค้าเป้าหมาย และสถานะ
- แถวอันดับ 1 มีพื้นหลัง highlight และ badge “แนะนำ”
- มี search และ sort เพื่อช่วยค้นหาและเปรียบเทียบ
- ใช้ progress bar แสดงสัดส่วนโอกาสเทียบกับอันดับ 1
- แต่ละแถวกดหรือใช้คีย์บอร์ดเพื่อเปิด detail panel ที่แสดง labor, villages, คะแนนรวม และวิธีคำนวณ

### Map card

- ใช้เป็นภาพประกอบเชิงพื้นที่
- แสดง pin หลักและ pin ของทำเลอื่นในรัศมี
- แสดงวงรัศมี 2 กม. พร้อม legend แยกห้องเช่า, แรงงาน และหมู่บ้าน
- ใน production ควรแทนที่ mock map ด้วย map provider ที่ระบบเลือกใช้

### Data pipeline / quality

- แสดงสถานะของแต่ละ data source
- แยกขั้นตอน scrape, normalize, integrate และ ranking
- แสดง data freshness และจำนวน record ของ source สำคัญ
- Quality score แสดงเป็น percentage พร้อม breakdown ด้าน completeness, correctness และ freshness
- แสดง warning เมื่อมีข้อมูล fallback หรือข้อจำกัดด้าน coverage
- แสดง lineage ตามลำดับ `realestate → labor / villages → integration → ranking`

## 6. Interaction principles

- Primary action ใช้สี Navy และมี hover elevation
- Link และ data action ใช้ Blue Accent
- Focus state ใช้ outline สีน้ำเงินอ่อนเพื่อรองรับ keyboard navigation
- Drawer ล็อก page scroll, ย้าย focus ไปปุ่มปิด, วน focus อยู่ภายใน drawer และรองรับ Escape/backdrop
- Navigation scroll ไปยัง section ที่เกี่ยวข้อง
- Search filter ตารางแบบทันที
- Sort ตารางตามคะแนน, ค่าเช่า หรือพื้นที่
- Mobile menu เปิด/ปิดด้วย drawer และปิดเมื่อเลือกเมนู
- ไม่ใช้ motion หนักหรือ transition ที่ทำให้ dashboard ดูเหมือน marketing page

## 7. Implementation notes

- Mock-up อยู่ที่ `mockups/index.html`
- แสดงเฉพาะข้อมูลและความสามารถที่มีแหล่งข้อมูลหรือมีแผน implement รองรับจริง ไม่สร้าง placeholder เช่น notification ขึ้นมาเพื่อเติมพื้นที่
- ปุ่ม action ที่ยังไม่มี flow จริงจะไม่แสดงใน mock-up
- ใช้ Tailwind CSS ผ่าน CDN สำหรับ utility classes และ theme tokens
- Custom CSS ใช้เฉพาะ visual system, glass effect, map mock-up, table และ responsive behavior
- ใช้ Google Fonts สำหรับ IBM Plex Sans Thai
- ก่อนนำไปใช้จริงควรแยก shared tokens, components และ data จาก template
- Credential และ API key ต้องไม่อยู่ใน HTML หรือ browser response
