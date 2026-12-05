import re
from typing import Any

from bs4 import BeautifulSoup

from core.schemas import RealEstateChallenge, RealEstateListingRecord

NUMBER_PATTERN = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
COORDS_QUERY_PATTERN = re.compile(r"[?&]q=([-+]?\d+(?:\.\d+)?),\s*([-+]?\d+(?:\.\d+)?)")
COORDS_PAIR_PATTERN = re.compile(r"([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)")


def _extract_first_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    match = NUMBER_PATTERN.search(text)
    if not match:
        return None
    return float(match.group(0).replace(",", ""))


def _extract_optional_int(value: Any) -> int | None:
    num = _extract_first_float(value)
    if num is None:
        return None
    return int(round(num))


def _parse_parking(raw_parking: Any) -> tuple[int, str]:
    if raw_parking is None:
        return 0, "ไม่มี"
    text = str(raw_parking).strip()
    if not text or "ไม่มี" in text:
        return 0, "ไม่มี"
    slots = _extract_optional_int(text)
    if slots is None or slots < 0:
        return 0, text
    return slots, text


def parse_challenge_html(html: str) -> RealEstateChallenge:
    if not html or not html.strip():
        raise ValueError("เนื้อหา HTML หน้าโจทย์ว่างเปล่า")

    soup = BeautifulSoup(html, "html.parser")
    title_el = soup.select_one("h2")
    brief_el = soup.select_one("div.brief")
    brief_paragraphs = (
        [p.get_text(" ", strip=True) for p in brief_el.select("p") if p.get_text(" ", strip=True)]
        if brief_el
        else []
    )

    sections: dict[str, list[str]] = {}
    for heading in soup.select("h3"):
        heading_text = heading.get_text(" ", strip=True)
        content: list[str] = []
        for sibling in heading.find_next_siblings():
            if sibling.name == "h3":
                break
            if sibling.name in {"ol", "ul"}:
                content.extend(
                    li.get_text(" ", strip=True)
                    for li in sibling.select("li")
                    if li.get_text(" ", strip=True)
                )
            elif sibling.name == "p" and heading_text != "สิ่งที่ต้องส่ง":
                txt = sibling.get_text(" ", strip=True)
                if txt:
                    content.append(txt)
        sections[heading_text] = content

    return RealEstateChallenge(
        title=title_el.get_text(" ", strip=True) if title_el else None,
        brief=brief_paragraphs,
        sections=sections,
        deliverables=sections.get("สิ่งที่ต้องส่ง", []),
        criteria=sections.get("เกณฑ์ตัดสิน", []),
        data_requirements=sections.get("ข้อมูล", []),
    )


def parse_listing_links_html(html: str) -> list[str]:
    if not html or not html.strip():
        return []
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for card in soup.select("div.card"):
        link_el = card.select_one("a[href^='/listings/']")
        if link_el and link_el.get("href"):
            links.append(str(link_el["href"]).strip())
    return links


def has_next_page_html(html: str, next_page: int) -> bool:
    """หากหน้าเว็บมีบล็อก .pager จะตรวจว่ามีลิงก์ไปหน้าถัดไปหรือไม่ (ถ้าไม่มีบล็อก .pager ให้คืน True เพื่อเช็คจาก card ว่าง)"""
    if not html or not html.strip():
        return False
    soup = BeautifulSoup(html, "html.parser")
    pager = soup.select_one(".pager")
    if pager is None:
        return True
    target = f"page={next_page}"
    return any(target in str(a.get("href") or "") for a in pager.select("a"))


def parse_listing_detail_html(html: str, listing_id: str) -> RealEstateListingRecord:
    if not html or not html.strip():
        raise ValueError(f"เนื้อหา HTML ของประกาศ {listing_id} ว่างเปล่า")

    soup = BeautifulSoup(html, "html.parser")

    # ชื่อประกาศจริงอยู่ที่ <h2> (ส่วน <h1> คือชื่อเว็บไซต์ใน <header>)
    h2_el = soup.select_one("h2")
    h1_el = soup.select_one("h1")
    title = (
        h2_el.get_text(" ", strip=True)
        if h2_el and h2_el.get_text(" ", strip=True)
        else (h1_el.get_text(" ", strip=True) if h1_el else "")
    )

    props: dict[str, str] = {}
    for row in soup.select("table.spec tr"):
        cells = row.find_all(["th", "td"])
        if len(cells) >= 2:
            label = cells[0].get_text(" ", strip=True).rstrip(":").strip()
            val = cells[1].get_text(" ", strip=True)
            if label:
                props[label] = val

    resolved_id = (props.get("รหัสประกาศ") or listing_id or "").strip()
    rent_baht = _extract_first_float(props.get("ค่าเช่า"))
    area_sqm = _extract_first_float(props.get("พื้นที่ใช้สอย"))
    if rent_baht is None:
        raise ValueError(f"ไม่พบตัวเลขค่าเช่าของประกาศ {resolved_id}")
    if area_sqm is None:
        raise ValueError(f"ไม่พบตัวเลขพื้นที่ใช้สอยของประกาศ {resolved_id}")

    floors = _extract_optional_int(props.get("จำนวนชั้น"))
    width_m = _extract_first_float(props.get("หน้ากว้าง"))
    parking_slots, parking_text = _parse_parking(props.get("ที่จอดรถ"))
    available_from = (props.get("ว่างตั้งแต่") or "").strip() or None
    address = (props.get("ที่ตั้ง") or "").strip()
    if not address:
        raise ValueError(f"ไม่พบที่ตั้งของประกาศ {resolved_id}")

    lat: float | None = None
    lon: float | None = None
    coord_link = soup.select_one(".map a, a[href*='google.com/maps']")
    if coord_link and coord_link.get("href"):
        m = COORDS_QUERY_PATTERN.search(str(coord_link.get("href")))
        if m:
            lat = float(m.group(1))
            lon = float(m.group(2))

    if (lat is None or lon is None) and props.get("พิกัด"):
        m2 = COORDS_PAIR_PATTERN.search(props["พิกัด"])
        if m2:
            lat = float(m2.group(1))
            lon = float(m2.group(2))

    if lat is None or lon is None:
        raise ValueError(f"ไม่พบพิกัดละติจูด/ลองจิจูดของประกาศ {resolved_id}")

    map_frame = soup.select_one("div.map iframe")
    map_url = str(map_frame["src"]).strip() if (map_frame and map_frame.get("src")) else None

    return RealEstateListingRecord(
        listing_id=resolved_id,
        title=title or resolved_id,
        rent_baht=rent_baht,
        area_sqm=area_sqm,
        floors=floors,
        width_m=width_m,
        parking_slots=parking_slots,
        parking_text=parking_text,
        available_from=available_from,
        address=address,
        latitude=lat,
        longitude=lon,
        map_url=map_url,
    )


def normalize_legacy_listing_dict(raw: dict[str, Any]) -> RealEstateListingRecord:
    listing_id = str(raw.get("listing_id") or raw.get("id") or "").strip()
    rent_baht = _extract_first_float(raw.get("rent_baht") if "rent_baht" in raw else raw.get("rent"))
    area_sqm = _extract_first_float(raw.get("area_sqm") if "area_sqm" in raw else raw.get("area"))
    if rent_baht is None or area_sqm is None:
        raise ValueError(f"แปลงตัวเลขค่าเช่า/พื้นที่ของข้อมูลเดิม {listing_id} ไม่สำเร็จ")

    floors = _extract_optional_int(raw.get("floors") if "floors" in raw else raw.get("floor"))
    width_m = _extract_first_float(raw.get("width_m") if "width_m" in raw else raw.get("width"))
    parking_slots, parking_text = _parse_parking(
        raw.get("parking_text") if "parking_text" in raw else raw.get("parking")
    )
    lat = _extract_first_float(raw.get("latitude"))
    lon = _extract_first_float(raw.get("longitude"))
    if lat is None or lon is None:
        raise ValueError(f"ไม่พบพิกัดในข้อมูลเดิมของประกาศ {listing_id}")

    title = str(raw.get("title") or listing_id).strip()
    address = str(raw.get("address") or "-").strip()
    avail = raw.get("available_from")
    avail_str = str(avail).strip() if avail else None
    map_url = str(raw.get("map_url")).strip() if raw.get("map_url") else None

    return RealEstateListingRecord(
        listing_id=listing_id,
        title=title,
        rent_baht=rent_baht,
        area_sqm=area_sqm,
        floors=floors,
        width_m=width_m,
        parking_slots=parking_slots,
        parking_text=parking_text,
        available_from=avail_str,
        address=address,
        latitude=lat,
        longitude=lon,
        map_url=map_url,
    )
