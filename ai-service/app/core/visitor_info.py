"""Public adult admission snapshots. Never treat an absent ticket as free."""

from datetime import UTC, datetime

CHECKED = datetime(2026, 12, 16, tzinfo=UTC)
NB = "https://hoilienhiepphunutinh.ninhbinh.gov.vn/trai-nghiem-du-lich/bang-gia-ve-mot-so-khu-diem-du-lich-trong-tinh-ninh-binh-thoi-diem-thang-72025-1890.html"
NB_LABEL = "Bảng giá Ninh Bình 07/2025 · cần kiểm tra lại"
# Price per standard adult, daytime hours if independently checked, source, conditions.
_RECORDS = {
    "bao-tang-cham": (60000, "07:00-17:00", "https://chammuseum.vn/", "Bảo tàng Điêu khắc Chăm"),
    "van-mieu": (
        70000,
        "08:00-17:00",
        "https://vanmieu.gov.vn/vi/visitor-information",
        "Văn Miếu · vé ban ngày",
    ),
    "bao-tang-chung-tich": (
        60000,
        "07:30-17:30",
        "https://ticket.baotangchungtichchientranh.vn/terms-and-conditions.html",
        "Bảo tàng Chứng tích Chiến tranh · quầy vé đóng 17:00",
    ),
    "trang-an": (250000, None, NB, NB_LABEL + " · gồm đò"),
    "tam-coc": (250000, None, NB, NB_LABEL + " · chưa gồm xe điện"),
    "co-do-hoa-lu": (20000, None, NB, NB_LABEL),
    "hang-mua": (100000, None, NB, NB_LABEL),
    "van-long": (100000, None, NB, NB_LABEL),
    "phat-diem": (0, None, NB, NB_LABEL),
    "thung-nham": (
        None,
        "07:00-17:00",
        "https://www.thungnham.com/?page=sign_in",
        "Thung Nham · khung giờ dùng vé",
    ),
}


def visitor_info(poi_id):
    if not poi_id or not poi_id.startswith("VN-GUIDE:"):
        return None
    slug = poi_id.split(":", 1)[1]
    row = _RECORDS.get(slug)
    if not row:
        return None
    price, hours, url, label = row
    return {
        "price": price,
        "hours": hours,
        "url": url,
        "label": label,
        "checked": CHECKED.date().isoformat(),
        "source_id": "S-ENTRY-" + slug.upper(),
    }


def published_hours(slug, fallback):
    info = visitor_info("VN-GUIDE:" + slug)
    return info["hours"] if info and info["hours"] else fallback


def admission_sources(ids):
    for slug in _RECORDS:
        info = visitor_info("VN-GUIDE:" + slug)
        if info["source_id"] in ids:
            yield info
