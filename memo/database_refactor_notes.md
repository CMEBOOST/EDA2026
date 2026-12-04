# บันทึกแผนปรับปรุงโครงสร้าง Database (Model Refactoring Memo)

## สิ่งที่ต้องทำต่อในอนาคต (Backlog)
- [ ] **ปรับ `Realestate_model` ใน `apps/realestate/models.py` จาก `JSONField` ก้อนเดียว ให้แตกเป็นตาราง Relational** เพื่อให้สอดคล้องกับโครงสร้างของ `apps/villages/models.py` (`Village` + `VillageSyncMeta`)

## เหตุผลและแนวทางออกแบบสำหรับ `Realestate_model` ใหม่
1. **ปัญหาของ `JSONField` เดิมใน `apps/realestate`:**
   - ข้อมูลห้องเช่าใน `data = JSONField()` ปัจจุบันเก็บค่าเป็นข้อความดิบติดหน่วย เช่น `"rent": "18,300 บาท"`, `"area": "87 ตร.ม."`, `"latitude": "15.193104"`
   - เวลาดึงไปคำนวณระยะทางรัศมี 2 กม. หรือทำกราฟเปรียบเทียบค่าเช่าในขั้น `integration` จะต้องคอยแปลงชนิดข้อมูลซ้ำและเสี่ยงเกิด bug หากข้อความผิดรูปแบบ
2. **โครงสร้างตารางใหม่ที่แนะนำ (`RealEstateListing` + `RealEstateChallengeMeta`):**
   - `RealEstateListing` (1 แถว = 1 ประกาศห้องเช่า):
     - `listing_id` (`CharField`, unique เช่น `RE283305`)
     - `title` (`CharField`)
     - `rent_baht` (`FloatField` หรือ `PositiveIntegerField` — แปลงเป็นตัวเลขล้วนก่อนบันทึก)
     - `area_sqm` (`FloatField` — ตัวเลขล้วน)
     - `floors` (`PositiveSmallIntegerField`, nullable)
     - `width_m` (`FloatField`, nullable)
     - `parking_Text` / `parking_slots`
     - `available_from` (`CharField`, nullable)
     - `address` (`TextField`, nullable)
     - `latitude` (`FloatField`), `longitude` (`FloatField`)
     - `map_url` (`URLField` / `TextField`, nullable)
     - `updated_at` (`DateTimeField(auto_now=True)`)
   - `RealEstateChallengeMeta`: เก็บข้อมูลโจทย์ (`challenge` JSON) และเวลาซิงค์ล่าสุดแยกต่างหาก
3. **หลักการเชื่อมต่อกับแอป `integration`:**
   - ทุก Service (`realestate`, `labor`, `villages`) แปลงข้อมูลผ่าน **Pydantic Schema** ให้เป็นตัวเลขมาตรฐานก่อนบันทึกลงตารางและก่อนส่งเข้า `integration`
   - ตาราง Relational ช่วยให้กรองเบื้องต้นด้วย Django ORM ได้ทันที (เช่น `Village.objects.filter(avg_income_per_person__gte=100000)`) ดูข้อมูลผ่าน Django Admin ได้ชัดเจน และใช้เป็น DB Fallback (`source="database"`) เวลาเว็บต้นทางติด Rate Limit (HTTP 409)
   - ส่วนการคำนวณระยะทาง Haversine รัศมี 2 กม. ให้คำนวณใน Python ที่แอป `integration` จากข้อมูลที่ normalize แล้ว (เร็วและไม่ต้องพึ่งพา GIS extension เพิ่มเติมบน SQLite)
