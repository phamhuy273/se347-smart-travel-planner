"""Curated iconic Vietnamese sightseeing highlights (`provenance_mode="catalog"`).

Supplements live OpenPoiService's 2 km downtown buffer in live mode so popular outer-ring
scenic complexes and cultural landmarks (e.g., Tràng An, Tam Cốc, Chợ nổi Cái Răng,
Ngũ Hành Sơn) appear alongside live OpenStreetMap POIs with accurate coordinates for real
OpenRouteService road routing. Never modifies fixture mode or benchmark fixtures.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.catalog_v2 import CatalogPoi, normalize
from app.core.regional_catalog import DINING, SIGHTS
from app.core.visitor_info import published_hours
from app.core.vn_transport_hubs import vi_place_display_name
from app.models.contracts_v2 import MinuteRange, SourceRefV2

SOURCE_VN_GUIDE_POI = "S-VN-GUIDE-POI"
_POLICY_VISIT_RANGE = MinuteRange(lower=30, upper=120)
_CATALOG_NOTE = (
    "Điểm tham quan nổi bật địa phương kèm tọa độ tham chiếu để OpenRouteService tính quãng đường; "
    "thời lượng tham khảo 30–120 phút. Giờ hoạt động cần xác nhận trước khi đi."
)

# Tuple fields: (slug, name, (lon, lat), categories, opening_hours)
_PoiSpec = tuple[str, str, tuple[float, float], tuple[str, ...], str | None]

_REGIONAL_POIS: dict[str, tuple[_PoiSpec, ...]] = {
    "ninh binh": (
        ("trang-an", "Khu du lịch sinh thái Tràng An", (105.9195, 20.2515), ("nature", "culture"), "07:00-17:00"),
        ("tam-coc", "Khu du lịch Tam Cốc – Bích Động", (105.9317, 20.2156), ("nature", "culture"), "07:00-17:30"),
        ("hang-mua", "Hang Múa – Đỉnh Ngọa Long", (105.9378, 20.2314), ("nature", "culture", "adventure"), "06:00-19:00"),
        ("co-do-hoa-lu", "Khu di tích Cố đô Hoa Lư", (105.9069, 20.2856), ("culture", "nature"), "07:00-17:00"),
        ("bai-dinh", "Quần thể Chùa Bái Đính", (105.8644, 20.2738), ("culture", "nature"), "06:00-18:00"),
        ("pho-co-hoa-lu", "Phố cổ Hoa Lư (Hồ Kỳ Lân)", (105.9736, 20.2584), ("culture", "relaxation"), "07:00-22:00"),
    ),
    "can tho": (
        ("ben-ninh-kieu", "Bến Ninh Kiều", (105.7885, 10.0329), ("culture", "food", "relaxation"), None),
        ("cho-noi-cai-rang", "Bến tàu đi Chợ nổi Cái Răng", (105.7445, 10.0020), ("culture", "food"), "05:30-11:00"),
        ("nha-co-binh-thuy", "Nhà cổ Bình Thủy", (105.7410, 10.0686), ("culture", "nature"), "08:00-17:30"),
        ("thien-vien-phuong-nam", "Thiền viện Trúc Lâm Phương Nam", (105.7024, 10.0099), ("culture", "nature", "relaxation"), "06:30-18:00"),
        ("chua-ong-can-tho", "Chùa Ông (Quảng Triệu Hội Quán)", (105.7879, 10.0319), ("culture",), "07:00-18:00"),
        ("lang-du-lich-my-khanh", "Làng du lịch sinh thái Mỹ Khánh", (105.7107, 10.0079), ("nature", "food", "family"), "07:30-17:30"),
    ),
    "da nang": (
        ("bao-tang-cham", "Bảo tàng Điêu khắc Chăm Đà Nẵng", (108.2236, 16.0608), ("culture",), "07:30-17:00"),
        ("ngu-hanh-son", "Danh thắng Ngũ Hành Sơn", (108.2633, 16.0033), ("nature", "culture"), "07:00-17:30"),
        ("chua-linh-ung", "Chùa Linh Ứng – Bán đảo Sơn Trà", (108.2772, 16.1003), ("culture", "nature"), "06:00-21:00"),
        ("bien-my-khe", "Bãi biển Mỹ Khê", (108.2464, 16.0596), ("nature", "relaxation"), None),
        ("cau-tinh-yeu", "Cầu Tình Yêu & Cá Chép Hóa Rồng", (108.2292, 16.0628), ("relaxation", "culture"), None),
        ("nha-tho-con-ga", "Nhà thờ Chính tòa Đà Nẵng", (108.2230, 16.0664), ("culture",), "08:00-17:00"),
    ),
    "hoi an": (
        ("pho-co-hoi-an", "Khu Phố cổ Hội An (Nhà cổ Tấn Ký)", (108.3264, 15.8768), ("culture", "food"), "07:30-21:30"),
        ("hoi-quan-phuc-kien", "Hội quán Phúc Kiến", (108.3292, 15.8777), ("culture", "food"), "07:30-17:30"),
        ("chua-cau-hoi-an", "Chùa Cầu (Cầu Nhật Bản)", (108.3257, 15.8770), ("culture", "food"), "07:30-21:30"),
        ("rung-dua-bay-mau", "Khu du lịch Rừng dừa Bảy Mẫu", (108.3688, 15.8752), ("nature", "adventure"), "07:00-17:30"),
        ("lang-gom-thanh-ha", "Làng gốm Thanh Hà", (108.3033, 15.8825), ("culture", "family"), "08:00-17:30"),
        ("bien-an-bang", "Bãi biển An Bàng", (108.3396, 15.9136), ("nature", "relaxation"), None),
    ),
    "ha noi": (
        ("ho-hoan-kiem", "Hồ Hoàn Kiếm & Đền Ngọc Sơn", (105.8524, 21.0307), ("culture", "relaxation"), "07:30-18:00"),
        ("van-mieu", "Văn Miếu – Quốc Tử Giám", (105.8355, 21.0285), ("culture",), "08:00-17:00"),
        ("hoang-thanh-thang-long", "Hoàng thành Thăng Long", (105.8403, 21.0352), ("culture",), "08:00-17:00"),
        ("bao-tang-dan-toc-hoc", "Bảo tàng Dân tộc học Việt Nam", (105.7988, 21.0404), ("culture", "family"), "08:30-17:30"),
    ),
    "ho chi minh": (
        ("dinh-doc-lap", "Dinh Độc Lập (Hội trường Thống Nhất)", (106.6953, 10.7770), ("culture",), "08:00-16:30"),
        ("bao-tang-chung-tich", "Bảo tàng Chứng tích Chiến tranh", (106.6921, 10.7795), ("culture",), "07:30-17:30"),
        ("buu-dien-trung-tam", "Bưu điện Trung tâm Sài Gòn & Đường sách", (106.7000, 10.7800), ("culture", "relaxation"), "07:30-18:00"),
        ("ben-bach-dang", "Công viên Bến Bạch Đằng", (106.7069, 10.7736), ("relaxation",), None),
    ),
    "hue": (
        ("dai-noi-hue", "Đại Nội Huế – Hoàng thành", (107.5784, 16.4698), ("culture",), "07:00-17:30"),
        ("chua-thien-mu", "Chùa Thiên Mụ", (107.5450, 16.4533), ("culture", "nature"), "06:30-18:00"),
        ("lang-khai-dinh", "Lăng Khải Định", (107.5906, 16.3991), ("culture",), "07:00-17:30"),
        ("cau-trang-tien", "Cầu Tràng Tiền & Công viên bờ sông Hương", (107.5887, 16.4691), ("relaxation", "culture"), None),
    ),
    "da lat": (
        ("ho-xuan-huong", "Hồ Xuân Hương & Quảng trường Lâm Viên", (108.4447, 11.9403), ("nature", "relaxation"), None),
        ("vuon-hoa-da-lat", "Vườn hoa Thành phố Đà Lạt", (108.4508, 11.9477), ("nature", "family"), "07:00-18:00"),
        ("thien-vien-truc-lam", "Thiền viện Trúc Lâm & Hồ Tuyền Lâm", (108.4366, 11.9022), ("nature", "culture"), "07:00-17:00"),
        ("dinh-bao-dai", "Dinh Bảo Đại (Dinh III)", (108.4295, 11.9309), ("culture",), "07:00-17:30"),
    ),
    "sa pa": (
        ("nha-tho-da-sapa", "Nhà thờ Đá & Quảng trường Sa Pa", (103.8419, 22.3359), ("culture",), None),
        ("nui-ham-rong", "Khu du lịch Núi Hàm Rồng", (103.8442, 22.3333), ("nature", "adventure"), "07:00-18:00"),
        ("ban-cat-cat", "Bản Cát Cát", (103.8303, 22.3274), ("culture", "nature"), "06:00-18:00"),
        ("ga-cap-treo-fansipan", "Khu du lịch Sun World Fansipan Legend", (103.8165, 22.3292), ("nature", "adventure"), "07:30-17:30"),
    ),
    "ha long": (
        ("cang-tau-ha-long", "Cảng tàu Du lịch Quốc tế Hạ Long", (107.0492, 20.9467), ("nature",), "07:00-18:00"),
        ("bao-tang-quang-ninh", "Bảo tàng Quảng Ninh", (107.0937, 20.9502), ("culture",), "08:00-17:00"),
        ("cong-vien-hoa-ha-long", "Công viên Hoa Hạ Long & Núi Bài Thơ", (107.0757, 20.9513), ("nature", "relaxation"), None),
    ),
    "nha trang": (
        ("thap-ba-ponagar", "Tháp Bà Ponagar", (109.1955, 12.2654), ("culture",), "06:00-17:30"),
        ("vien-hai-duong-hoc", "Viện Hải dương học Nha Trang", (109.2145, 12.2078), ("nature", "family"), "06:00-18:00"),
        ("chua-long-son", "Chùa Long Sơn", (109.1806, 12.2512), ("culture",), "06:30-18:00"),
        ("bai-bien-tran-phu", "Bãi biển Trần Phú & Quảng trường 2/4", (109.1972, 12.2389), ("nature", "relaxation"), None),
    ),
    "phu quoc": (
        ("dinh-cau", "Dinh Cậu & Bãi biển Dương Đông", (103.9561, 10.2173), ("culture", "nature"), None),
        ("chua-ho-quoc", "Thiền viện Trúc Lâm Hộ Quốc", (104.0419, 10.1235), ("culture", "nature"), "06:00-18:00"),
        ("bai-sao", "Bãi Sao Phú Quốc", (104.0365, 10.0558), ("nature", "relaxation"), None),
    ),
}

_KEY_ALIASES = {
    "thanh pho ho chi minh": "ho chi minh",
    "ho chi minh city": "ho chi minh",
    "quang nam": "hoi an",
    "thua thien hue": "hue",
    "lam dong": "da lat",
    "lao cai": "sa pa",
    "quang ninh": "ha long",
    "khanh hoa": "nha trang",
    "kien giang": "phu quoc",
}


def vn_guide_poi_source_ref(*, retrieved_at: datetime | None = None) -> SourceRefV2:
    """Register S-VN-GUIDE-POI as a transparent catalog source in live responses."""
    return SourceRefV2(
        id=SOURCE_VN_GUIDE_POI,
        provider="vietroute-vn-destination-guide",
        kind="poi",
        retrieved_at=retrieved_at or datetime.now(UTC),
        attribution=(
            "Danh mục địa danh du lịch tiêu biểu Việt Nam (tọa độ tham chiếu kết hợp định tuyến "
            "OpenRouteService). © OpenStreetMap contributors (ODbL), Wikivoyage "
            "(CC BY-SA), Cổng du lịch Cần Thơ. Giờ hoạt động mang tính tham khảo."
        ),
        provenance_mode="catalog",
    )


def regional_highlights_for(place_name: str, province: str, *, extended: bool = False) -> list[CatalogPoi]:
    """Return curated regional landmark CatalogPoi entries for matching VN destinations."""
    candidates = (
        normalize(vi_place_display_name(place_name)),
        normalize(vi_place_display_name(province)),
        normalize(place_name),
        normalize(province),
    )
    key = None
    for cand in candidates:
        mapped = _KEY_ALIASES.get(cand, cand)
        if mapped in _REGIONAL_POIS:
            key = mapped
            break
    if key is None:
        return []
    records = list(_REGIONAL_POIS[key])
    if extended:
        records.extend(row[:5] for row in SIGHTS.get(key, ()))
    sights = [
        CatalogPoi(
            poi_id=f"VN-GUIDE:{slug}",
            name=name,
            coordinates=coords,
            categories=categories,
            visit_minutes_range=_POLICY_VISIT_RANGE,
            source_ids=(SOURCE_VN_GUIDE_POI,),
            visit_minutes_note=_CATALOG_NOTE,
            opening_hours=published_hours(slug, opening_hours),
        )
        for slug, name, coords, categories, opening_hours in records
    ]
    if extended:
        sights.extend(
            CatalogPoi(
                poi_id=f"VN-MEAL:{osm_id}", name=name, coordinates=coords, categories=("food",),
                visit_minutes_range=_POLICY_VISIT_RANGE, source_ids=(SOURCE_VN_GUIDE_POI,),
                visit_minutes_note=_CATALOG_NOTE, opening_hours=hours, dining=kind,
            )
            for osm_id, name, coords, kind, hours in DINING.get(key, ())
        )
    return sights
