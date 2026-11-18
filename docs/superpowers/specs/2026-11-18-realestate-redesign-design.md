# Design Document: Real Estate Page Redesign (realestate.html)

- **Date:** 2026-11-18
- **Topic:** Redesign `templates/realestate/realestate.html` with Tailwind CSS & Leaflet
- **Target App:** `apps/realestate`
- **Selected Approach:** Approach 1 (Full Dashboard View)

## 1. Intent and Why
หน้า `realestate.html` เดิมแสดงผลเพียงชื่อ ค่าเช่า ที่อยู่ และแผนที่แบบพื้นฐาน ขาดข้อมูลบริบทโจทย์ของกลุ่ม 4 และฟิลด์ข้อมูลสเปกเชิงลึกของห้องเช่า เช่น จำนวนชั้น, หน้ากว้าง, ที่จอดรถ, วันว่าง และพิกัดละติจูด/ลองจิจูด
การออกแบบใหม่นี้มีวัตถุประสงค์เพื่อยกระดับ UI/UX ให้เป็น **Location Intelligence Dashboard** ตามแนวทาง Corporate Navy + Slate + Soft Glass (อ้างอิง `docs/mockups/design.md`) โดยนำเสนอข้อมูลครบถ้วนทั้ง 5 ข้อตามที่กำหนด

## 2. Requirements & Goals

### Functional Requirements:
1. **Section 1 - Project Brief (รายละเอียดโจทย์ทั้งหมด):**
   - แสดงชื่องาน: ร้านสินค้านำเข้าและอาหารพรีเมียม (จ.อุบลราชธานี)
   - แสดงเกณฑ์ตัดสิน: ลูกค้าเป้าหมายในรัศมี 2 กม. (แรงงานเงินเดือน $\ge 35,000$ บ. ถ่วงน้ำหนัก `sample_weight` + ประชากรหมู่บ้าน จปฐ. รายได้เฉลี่ย $\ge 100,000$ บ./ปี ข้อมูลปี 2568 สำรอง 2567)
   - แสดงขอบเขตข้อมูล: ห้องเช่าเป้าหมาย 7 แห่งจากระบบ `sim-realestate`
2. **Section 2 - Overview Map & Quick Stats:**
   - สรุปสถิติเบื้องต้น: จำนวนห้อง (7 ห้อง), ช่วงราคาค่าเช่า, ช่วงขนาดพื้นที่
   - แผนที่ภาพรวม Leaflet.js ปักหมุดทั้ง 7 ห้อง มี Popup ข้อมูลย่อ และปรับขอบเขต (fitBounds) อัตโนมัติ
3. **Section 3 - Listings Card Grid:**
   - Grid แสดงผลแบบ Responsive (1 คอลัมน์บนจอเล็ก, 2 คอลัมน์บนจอแท็บเล็ต, 3 คอลัมน์บนจอเดสก์ท็อป)
   - แสดงข้อมูลครบทั้ง 10 ฟิลด์:
     1. รหัสประกาศ (`id`)
     2. ชื่อประกาศ (`title`)
     3. ค่าเช่าต่อเดือน (`rent`)
     4. พื้นที่ใช้สอย (`area`)
     5. จำนวนชั้น (`floor`)
     6. หน้ากว้าง (`width`)
     7. ที่จอดรถ (`parking`)
     8. วันที่ว่าง (`available_from`)
     9. ที่ตั้ง (`address`)
     10. พิกัดละติจูดและลองจิจูด (`latitude`, `longitude`)
4. **Section 4 - Card Mini-map:**
   - Mini-map Leaflet แยกเฉพาะแต่ละการ์ด (ความสูง ~180-200px) แสดงตำแหน่งห้องเช่านั้น ๆ
   - ลิงก์ปุ่มสำหรับเปิดดูใน Google Maps ภายนอก

### Non-Goals:
- ไม่นำข้อมูลคะแนนหรือการเชื่อมโยงจาก `labor` และ `villages` มาแสดงในหน้านี้ (จะทำในหน้า Integration)
- ไม่ปรับเปลี่ยน business logic ของการ scrape ยกเว้นการจัดเตรียม field ให้ template ใช้งานได้สะดวก

## 3. Approaches Considered

1. **Approach 1: Full Dashboard View (Selected)**
   - เรียงลำดับ: Brief โจทย์ $\rightarrow$ Quick Stats $\rightarrow$ แผนที่ภาพรวม 7 จุด $\rightarrow$ Card Grid พร้อม Mini-map รายห้อง
   - **Trade-offs:** ข้อมูลครบ จบในหน้าเดียว เล่าเรื่องจากโจทย์สู่ภาพรวมและรายละเอียดชัดเจน แต่ต้องจัดการความสูงและประสิทธิภาพการเรนเดอร์แผนที่หลายตัวให้ลื่นไหล
2. **Approach 2: Collapsible / Tabbed View**
   - ซ่อนส่วนโจทย์และแผนที่ใหญ่ไว้ในแท็บหรือ Accordion
   - **Trade-offs:** ประหยัดพื้นที่หน้าจอ แต่เพิ่มขั้นตอนการคลิกให้ผู้ตรวจหรือผู้ใช้งาน

## 4. UI/UX & Tailwind Guidelines
- **Header & Brief:** พื้นหลัง Slate Navy (`bg-slate-900` หรือ `bg-slate-800`), ตัวอักษรสีขาว/สีอ่อน มี Border Accent
- **Card Design:** พื้นหลังสีขาว ขอบมน (`rounded-xl`), เงาเบาบาง (`shadow-sm hover:shadow-md transition`), ขอบสีเทาอ่อน (`border border-slate-200`)
- **Key-Value Specs:** แสดงผลเป็น 2 คอลัมน์ด้วย `grid grid-cols-2 gap-2 text-sm bg-slate-50 p-3 rounded-lg`
- **Mini-map:** จัดการ resize ด้วย `invalidateSize()` และปิด `scrollWheelZoom` เพื่อไม่ให้รบกวนการ scroll หน้าจอของผู้ใช้
