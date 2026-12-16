"""Vietnam transport hub reference catalog and Vietnamese place/transit phrasing helpers.

Used strictly for live-mode clarity enhancements and transparent reference guidance
(`provenance_mode="catalog"`, source `S-VN-HUB-REF`). Never alters fixture outputs or
claims unverified carrier timetables as live-verified schedules.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from app.core.catalog_v2 import RouteEstimate, normalize
from app.models.contracts_v2 import ResolvedPlaceV2, SourceRefV2, TransportSelection

SOURCE_VN_HUB_REF = "S-VN-HUB-REF"

MODE_LABELS_VI: dict[str, str] = {
    "car": "Ô tô",
    "motorbike": "Xe máy",
    "coach": "Xe khách",
    "train": "Tàu hỏa",
    "flight": "Máy bay",
    "walk": "Đi bộ",
    "other": "Phương tiện khác",
}

_VN_PLACE_DISPLAY_MAP: dict[str, str] = {
    "hanoi": "Hà Nội",
    "ha noi": "Hà Nội",
    "ho chi minh": "TP. Hồ Chí Minh",
    "ho chi minh city": "TP. Hồ Chí Minh",
    "thanh pho ho chi minh": "TP. Hồ Chí Minh",
    "tp ho chi minh": "TP. Hồ Chí Minh",
    "saigon": "TP. Hồ Chí Minh",
    "ninh binh": "Ninh Bình",
    "da nang": "Đà Nẵng",
    "hoi an": "Hội An",
    "quang nam": "Quảng Nam",
    "can tho": "Cần Thơ",
    "hue": "Huế",
    "thua thien hue": "Thừa Thiên Huế",
    "da lat": "Đà Lạt",
    "lam dong": "Lâm Đồng",
    "nha trang": "Nha Trang",
    "khanh hoa": "Khánh Hòa",
    "ha long": "Hạ Long",
    "quang ninh": "Quảng Ninh",
    "sa pa": "Sa Pa",
    "sapa": "Sa Pa",
    "lao cai": "Lào Cai",
    "phu quoc": "Phú Quốc",
    "kien giang": "Kiên Giang",
    "vung tau": "Vũng Tàu",
    "ba ria vung tau": "Bà Rịa – Vũng Tàu",
    "quy nhon": "Quy Nhơn",
    "binh dinh": "Bình Định",
    "quang ngai": "Quảng Ngãi",
    "hai phong": "Hải Phòng",
    "thanh hoa": "Thanh Hóa",
    "nghe an": "Nghệ An",
    "vinh": "Vinh",
    "quang binh": "Quảng Bình",
    "dong hoi": "Đồng Hới",
    "phan thiet": "Phan Thiết",
    "binh thuan": "Bình Thuận",
    "bac lieu": "Bạc Liêu",
    "hoa binh": "Hòa Bình",
    "ha giang": "Hà Giang",
    "cao bang": "Cao Bằng",
    "son la": "Sơn La",
    "moc chau": "Mộc Châu",
    "vinh phuc": "Vĩnh Phúc",
    "tam dao": "Tam Đảo",
    "dak lak": "Đắk Lắk",
    "buon ma thuot": "Buôn Ma Thuột",
    "an giang": "An Giang",
    "chau doc": "Châu Đốc",
    "ca mau": "Cà Mau",
    "ben tre": "Bến Tre",
    "dong nai": "Đồng Nai",
    "binh duong": "Bình Dương",
    "thai nguyen": "Thái Nguyên",
    "ninh thuan": "Ninh Thuận",
    "phan rang": "Phan Rang – Tháp Chàm",
    "phu yen": "Phú Yên",
    "tuy hoa": "Tuy Hòa",
    "kon tum": "Kon Tum",
    "gia lai": "Gia Lai",
    "pleiku": "Pleiku",
    "tay ninh": "Tây Ninh",
    "long an": "Long An",
    "tien giang": "Tiền Giang",
    "my tho": "Mỹ Tho",
    "vinh long": "Vĩnh Long",
    "dong thap": "Đồng Tháp",
    "soc trang": "Sóc Trăng",
    "tra vinh": "Trà Vinh",
    "hau giang": "Hậu Giang",
    "ha tinh": "Hà Tĩnh",
    "quang tri": "Quảng Trị",
    "bac kan": "Bắc Kạn",
    "tuyen quang": "Tuyên Quang",
    "yen bai": "Yên Bái",
    "dien bien": "Điện Biên",
    "lai chau": "Lai Châu",
    "lang son": "Lạng Sơn",
    "bac giang": "Bắc Giang",
    "bac ninh": "Bắc Ninh",
    "hai duong": "Hải Dương",
    "hung yen": "Hưng Yên",
    "nam dinh": "Nam Định",
    "thai binh": "Thái Bình",
    "ha nam": "Hà Nam",
    "phu tho": "Phú Thọ",
}

_COACH_HUBS: dict[str, tuple[str, str | None, bool]] = {
    "ninh binh": ("Bến xe Ninh Bình", None, True),
    "can tho": ("Bến xe Trung tâm TP. Cần Thơ", None, True),
    "da nang": ("Bến xe Trung tâm Đà Nẵng", None, True),
    "hoi an": (
        "Bến xe Hội An (hoặc điểm đón trả trung tâm Hội An)",
        "Nhiều nhà xe chạy thẳng trung tâm hoặc trung chuyển từ Đà Nẵng",
        True,
    ),
    "hue": ("Bến xe Phía Nam / Phía Bắc Huế", None, True),
    "da lat": ("Bến xe Liên tỉnh Đà Lạt", None, True),
    "nha trang": ("Bến xe Phía Nam Nha Trang", None, True),
    "ha long": ("Bến xe Bãi Cháy (Hạ Long)", None, True),
    "sa pa": ("Bến xe Sa Pa (trung tâm thị xã)", None, True),
    "vung tau": ("Bến xe Vũng Tàu", None, True),
    "hai phong": ("Bến xe Vĩnh Niệm / Thượng Lý (Hải Phòng)", None, True),
    "quy nhon": ("Bến xe Quy Nhơn", None, True),
    "quang ngai": ("Bến xe Quảng Ngãi", None, True),
    "ha giang": ("Bến xe Hà Giang", None, True),
    "hoa binh": ("Bến xe Trung tâm Hòa Bình", None, True),
    "bac lieu": ("Bến xe Bạc Liêu", None, True),
    "phan thiet": ("Bến xe Bắc Phan Thiết", None, True),
    "vinh": ("Bến xe Bắc Vinh", None, True),
    "dong hoi": ("Bến xe Đồng Hới", None, True),
    "buon ma thuot": ("Bến xe Phía Nam Buôn Ma Thuột", None, True),
}

_TRAIN_HUBS: dict[str, tuple[str, str | None, bool]] = {
    "ha noi": ("Ga Hà Nội (120 Lê Duẩn)", None, True),
    "ho chi minh": ("Ga Sài Gòn (Quận 3, TP. HCM)", None, True),
    "ninh binh": ("Ga Ninh Bình (P. Thanh Bình)", None, True),
    "da nang": ("Ga Đà Nẵng (202 Hải Phòng)", None, True),
    "hue": ("Ga Huế (P. Phường Đúc)", None, True),
    "nha trang": ("Ga Nha Trang (17 Thái Nguyên)", None, True),
    "hai phong": ("Ga Hải Phòng (75 Lương Khánh Thiện)", None, True),
    "lao cai": ("Ga Lào Cai", None, True),
    "sa pa": (
        "Ga Lào Cai (cách Sa Pa ~35 km)",
        "Tuyến đường sắt kết thúc tại Ga Lào Cai; cần đi thêm xe buýt/taxi ~50–60 phút lên Sa Pa",
        False,
    ),
    "hoi an": (
        "Ga Đà Nẵng hoặc Ga Tam Kỳ",
        "Hội An không có ga đường sắt riêng; cần đi thêm ô tô/taxi ~40–50 phút từ ga",
        False,
    ),
    "da lat": (
        "Ga Nha Trang hoặc Ga Tháp Chàm (tham khảo)",
        "Hiện không có tàu khách Bắc–Nam chạy thẳng lên Đà Lạt; cần trung chuyển đường bộ",
        False,
    ),
    "can tho": (
        "Ga Sài Gòn (trung chuyển đường bộ về Cần Thơ)",
        "Đồng bằng sông Cửu Long chưa có tuyến đường sắt hành khách trực tiếp tới Cần Thơ",
        False,
    ),
    "quy nhon": ("Ga Diêu Trì / Ga Quy Nhơn", None, True),
    "quang ngai": ("Ga Quảng Ngãi", None, True),
    "dong hoi": ("Ga Đồng Hới", None, True),
    "vinh": ("Ga Vinh", None, True),
    "thanh hoa": ("Ga Thanh Hóa", None, True),
    "phan thiet": ("Ga Phan Thiết / Ga Bình Thuận", None, True),
    "ha long": (
        "Ga Hạ Long (tuyến ngắn) hoặc trung chuyển từ Hà Nội",
        "Tần suất tàu khách tới Hạ Long hạn chế; nên kiểm tra lịch chạy thực tế trước khi đặt",
        False,
    ),
    "vung tau": (
        "Ga Sài Gòn (trung chuyển đường bộ về Vũng Tàu)",
        "Vũng Tàu không có ga đường sắt trực tiếp",
        False,
    ),
    "phu quoc": (
        "Không có đường sắt tới đảo Phú Quốc",
        "Cần đi máy bay hoặc kết hợp đường bộ + tàu cao tốc từ Rạch Giá/Hà Tiên",
        False,
    ),
}

_FLIGHT_HUBS: dict[str, tuple[str, str | None, bool]] = {
    "ha noi": ("Sân bay Quốc tế Nội Bài (HAN)", None, True),
    "ho chi minh": ("Sân bay Quốc tế Tân Sơn Nhất (SGN)", None, True),
    "da nang": ("Sân bay Quốc tế Đà Nẵng (DAD)", None, True),
    "hoi an": (
        "Sân bay Quốc tế Đà Nẵng (DAD)",
        "Hội An không có sân bay riêng; hạ cánh tại Đà Nẵng và đi xe ~45 phút (30 km) về Hội An",
        False,
    ),
    "can tho": ("Sân bay Quốc tế Cần Thơ (VCA)", None, True),
    "hue": ("Sân bay Quốc tế Phú Bài (HUI)", None, True),
    "da lat": ("Sân bay Liên Khương (DLI)", None, True),
    "nha trang": ("Sân bay Quốc tế Cam Ranh (CXR)", None, True),
    "phu quoc": ("Sân bay Quốc tế Phú Quốc (PQC)", None, True),
    "hai phong": ("Sân bay Quốc tế Cát Bi (HPH)", None, True),
    "ha long": (
        "Sân bay Quốc tế Vân Đồn (VDO) hoặc Cát Bi (HPH)",
        "Hạ cánh tại Vân Đồn/Cát Bi rồi di chuyển đường bộ ~45–60 phút vào trung tâm Hạ Long",
        False,
    ),
    "quy nhon": ("Sân bay Phù Cát (UIH)", None, True),
    "quang ngai": (
        "Sân bay Chu Lai (VCL)",
        "Quảng Ngãi dùng Sân bay Chu Lai (cách trung tâm ~35 km)",
        False,
    ),
    "dong hoi": ("Sân bay Đồng Hới (VDH)", None, True),
    "vinh": ("Sân bay Quốc tế Vinh (VII)", None, True),
    "thanh hoa": ("Sân bay Thọ Xuân (THD)", None, True),
    "buon ma thuot": ("Sân bay Buôn Ma Thuột (BMV)", None, True),
    "ca mau": ("Sân bay Cà Mau (CAH)", None, True),
    "ninh binh": (
        "Sân bay Nội Bài (HAN) hoặc Thọ Xuân (THD)",
        "Ninh Bình không có sân bay riêng; di chuyển đường bộ ~90–120 phút từ HAN hoặc THD",
        False,
    ),
    "sa pa": (
        "Sân bay Nội Bài (HAN)",
        "Sa Pa không có sân bay; thường bay tới Nội Bài (HAN) rồi đi xe khách/tàu lên Lào Cai – Sa Pa",
        False,
    ),
    "vung tau": (
        "Sân bay Tân Sơn Nhất (SGN)",
        "Vũng Tàu chưa có sân bay dân dụng thương mại; bay tới SGN rồi đi xe đường bộ ~2 giờ",
        False,
    ),
    "hoa binh": (
        "Sân bay Nội Bài (HAN)",
        "Hòa Bình không có sân bay riêng; bay tới Nội Bài (HAN) rồi đi đường bộ ~90 phút",
        False,
    ),
    "bac lieu": (
        "Sân bay Cần Thơ (VCA) hoặc Cà Mau (CAH)",
        "Bạc Liêu không có sân bay riêng; hạ cánh tại Cần Thơ/Cà Mau rồi đi đường bộ ~1,5–2 giờ",
        False,
    ),
}


@dataclass(frozen=True)
class HubResolution:
    """Reference hub description for an origin/destination place and transport mode."""

    hub_name: str
    hub_note: str | None = None
    direct_service: bool = True
    hub_coordinates: tuple[float, float] | None = None


_VERIFIED_HUB_COORDS: dict[tuple[str, str], tuple[float, float]] = {
    ("coach", "can tho"): (105.7586, 10.0059),
    ("coach", "ninh binh"): (105.9776, 20.2449),
    ("coach", "ho chi minh"): (106.6194, 10.7418),
    ("train", "ha noi"): (105.8410, 21.0243),
    ("train", "ninh binh"): (105.9806, 20.2429),
    ("flight", "ha noi"): (105.8025, 21.2162),
    ("flight", "da nang"): (108.2028, 16.0549),
    ("flight", "hoi an"): (108.2028, 16.0549),
    ("flight", "ho chi minh"): (106.6626, 10.8136),
    ("flight", "can tho"): (105.7119, 10.0851),
}


def vn_hub_source_ref(*, retrieved_at: datetime | None = None) -> SourceRefV2:
    """Return SourceRefV2 registering the curated Vietnam hub reference catalog."""
    return SourceRefV2(
        id=SOURCE_VN_HUB_REF,
        provider="vietroute-vn-hub-catalog",
        kind="policy",
        retrieved_at=retrieved_at or datetime.now(UTC),
        attribution=(
            "Danh mục bến xe, nhà ga, sân bay và khung giờ di chuyển tham khảo tại Việt Nam "
            "(VietRoute); không phải lịch trình hoặc vé đặt trực tiếp của hãng vận tải."
        ),
        provenance_mode="catalog",
    )


def vi_mode_label(mode: str, custom_label: str | None = None) -> str:
    """Translate concrete transport enum values into clear Vietnamese."""
    if mode == "other" and custom_label:
        return custom_label.strip()
    return MODE_LABELS_VI.get(mode, mode)


def has_vietnamese_diacritics(text: str) -> bool:
    """Return True if text already includes Vietnamese tonal or đ diacritics."""
    for ch in text:
        if ch in ("đ", "Đ"):
            return True
        if ord(ch) > 127:
            decomposed = unicodedata.normalize("NFD", ch)
            if any(unicodedata.combining(sub) for sub in decomposed):
                return True
    return False


def _place_key(name: str, province: str | None = None) -> str:
    raw = normalize(re.sub(r"[.\-_,/]+", " ", name))
    for prefix in ("thanh pho ", "tp ", "tinh ", "thi xa "):
        if raw.startswith(prefix):
            raw = raw[len(prefix) :].strip()
            break
    for suffix in (" city", " province", " district", " town"):
        if raw.endswith(suffix):
            raw = raw[: -len(suffix)].strip()
            break
    if raw in _PLACE_KEY_ALIASES:
        return _PLACE_KEY_ALIASES[raw]
    if province:
        prov_norm = normalize(re.sub(r"[.\-_,/]+", " ", province))
        for prefix in ("thanh pho ", "tp ", "tinh "):
            if prov_norm.startswith(prefix):
                prov_norm = prov_norm[len(prefix) :].strip()
                break
        for suffix in (" city", " province"):
            if prov_norm.endswith(suffix):
                prov_norm = prov_norm[: -len(suffix)].strip()
                break
        if prov_norm in _PLACE_KEY_ALIASES:
            return _PLACE_KEY_ALIASES[prov_norm]
        if raw in ("chi minh", "ho chi minh"):
            return "ho chi minh"
        if prov_norm in _VN_PLACE_DISPLAY_MAP and raw not in _VN_PLACE_DISPLAY_MAP:
            return raw
    return raw


_PLACE_KEY_ALIASES = {
    "tphcm": "ho chi minh",
    "tp hcm": "ho chi minh",
    "hcm": "ho chi minh",
    "saigon": "ho chi minh",
    "hn": "ha noi",
    "hanoi": "ha noi",
    "danang": "da nang",
    "hoian": "hoi an",
    "cantho": "can tho",
    "ninhbinh": "ninh binh",
    "dalat": "da lat",
    "nhatrang": "nha trang",
    "halong": "ha long",
    "sapa": "sa pa",
    "phuquoc": "phu quoc",
    "vungtau": "vung tau",
    "quynhon": "quy nhon",
    "quangngai": "quang ngai",
    "haiphong": "hai phong",
    "hoabinh": "hoa binh",
    "baclieu": "bac lieu",
}


def vi_place_display_name(raw_name: str) -> str:
    """Convert unaccented/English Pelias place names to clean accented Vietnamese."""
    cleaned = raw_name.strip()
    if not cleaned or has_vietnamese_diacritics(cleaned):
        return cleaned
    normed = normalize(re.sub(r"[.\-_,/]+", " ", cleaned))
    for prefix in ("thanh pho ", "tp ", "tinh ", "thi xa "):
        if normed.startswith(prefix):
            normed = normed[len(prefix) :].strip()
            break
    for suffix in (" city", " province", " district", " town"):
        if normed.endswith(suffix):
            normed = normed[: -len(suffix)].strip()
            break
    key = _PLACE_KEY_ALIASES.get(normed, normed)
    return _VN_PLACE_DISPLAY_MAP.get(key, cleaned)


def haversine_km(c1: tuple[float, float], c2: tuple[float, float]) -> float:
    """Compute approximate great-circle distance in kilometers from (lon, lat) pairs."""
    lon1, lat1 = math.radians(c1[0]), math.radians(c1[1])
    lon2, lat2 = math.radians(c2[0]), math.radians(c2[1])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2.0 * math.asin(min(1.0, math.sqrt(a)))


def resolve_hub(
    place_name: str,
    province: str,
    mode: str,
    *,
    partner_coords: tuple[float, float] | None = None,
) -> HubResolution:
    """Resolve a concrete Vietnamese bus station, train station, airport, or center point."""
    display = vi_place_display_name(place_name)
    key = _place_key(display, province)
    prov_key = _place_key(vi_place_display_name(province), None)

    if mode == "coach":
        if key == "ha noi":
            if partner_coords is not None and partner_coords[1] >= 20.85:
                return HubResolution(
                    "Bến xe Mỹ Đình / Gia Lâm (Hà Nội)",
                    "Tuyến phía Bắc/Đông Bắc thường xuất bến Mỹ Đình hoặc Gia Lâm",
                    True,
                    (105.7785, 21.0285),
                )
            return HubResolution(
                "Bến xe Giáp Bát / Nước Ngầm (Hà Nội)",
                "Tuyến đi Ninh Bình, Thanh Hóa và miền Trung/Nam thường đón tại Giáp Bát hoặc Nước Ngầm",
                True,
                (105.8414, 20.9794),
            )
        if key == "ho chi minh":
            # Southwest Mekong Delta sits west/south of HCMC center (~106.7, 10.75)
            if partner_coords is not None and partner_coords[0] < 106.6 and partner_coords[1] < 10.9:
                return HubResolution(
                    "Bến xe Miền Tây (TP. Hồ Chí Minh)",
                    "Các tuyến xe khách đi Cần Thơ và ĐBSCL xuất phát chủ yếu tại Bến xe Miền Tây (Q. Bình Tân)",
                    True,
                    (106.6194, 10.7418),
                )
            return HubResolution(
                "Bến xe Miền Đông mới / An Sương (TP. Hồ Chí Minh)",
                "Các tuyến miền Trung, Đà Lạt, Vũng Tàu thường đón tại Bến xe Miền Đông mới hoặc điểm đón trung tâm",
                True,
            )
        match = _COACH_HUBS.get(key) or _COACH_HUBS.get(prov_key)
        if match:
            return HubResolution(*match, hub_coordinates=_VERIFIED_HUB_COORDS.get(("coach", key)))
        return HubResolution(f"Bến xe trung tâm {display}", None, True)

    if mode == "train":
        match = _TRAIN_HUBS.get(key) or _TRAIN_HUBS.get(prov_key)
        if match:
            return HubResolution(*match, hub_coordinates=_VERIFIED_HUB_COORDS.get(("train", key)))
        return HubResolution(
            f"Ga đường sắt gần khu vực {display} (nếu tuyến có dừng)",
            "Cần kiểm tra ga đón/trả cụ thể trên hệ thống Đường sắt Việt Nam (dsvn.vn)",
            False,
        )

    if mode == "flight":
        match = _FLIGHT_HUBS.get(key) or _FLIGHT_HUBS.get(prov_key)
        if match:
            return HubResolution(*match, hub_coordinates=_VERIFIED_HUB_COORDS.get(("flight", key)))
        return HubResolution(
            f"Sân bay gần {display} nhất (tham khảo)",
            f"{display} có thể cần bay tới sân bay vùng lân cận rồi trung chuyển đường bộ",
            False,
        )

    return HubResolution(f"Trung tâm {display}", None, True)


def build_live_anchor_name(
    *,
    role: Literal[
        "outbound_origin",
        "outbound_dest",
        "return_dest",
        "return_origin",
        "stay_checkin",
        "stay_checkout",
        "same_place_origin",
        "same_place_end",
    ],
    place: ResolvedPlaceV2,
    intercity_mode: str,
    intercity_label: str | None = None,
    partner_place: ResolvedPlaceV2 | None = None,
) -> str:
    """Build a concrete, traveler-friendly Vietnamese anchor stop name in live mode."""
    display = vi_place_display_name(place.name)
    mode_vi = vi_mode_label(intercity_mode, intercity_label)
    partner_coords = partner_place.coordinates if partner_place is not None else None
    is_hub_mode = intercity_mode in ("coach", "train", "flight")
    hub = resolve_hub(display, place.province, intercity_mode, partner_coords=partner_coords)

    if role == "stay_checkin":
        return f"Khu vực lưu trú trung tâm {display} (Nhận phòng & nghỉ đêm)"
    if role == "stay_checkout":
        return f"Khởi hành từ khu vực lưu trú trung tâm {display}"
    if role == "same_place_origin":
        return f"Xuất phát: Trung tâm {display}"
    if role == "same_place_end":
        return f"Kết thúc hành trình tại trung tâm {display}"
    if role == "outbound_origin":
        suffix = f" — {mode_vi} (tham khảo)" if is_hub_mode else f" ({mode_vi})"
        return f"Xuất phát: {hub.hub_name}{suffix}"
    if role == "outbound_dest":
        suffix = f" — {mode_vi} (tham khảo)" if is_hub_mode else f" ({mode_vi})"
        return f"Điểm đến: {hub.hub_name}{suffix}"
    if role == "return_dest":
        suffix = f" — {mode_vi} (tham khảo)" if is_hub_mode else f" ({mode_vi})"
        return f"Điểm khởi hành chiều về: {hub.hub_name}{suffix}"
    return f"Về đến: {hub.hub_name} (kết thúc hành trình)"


def _format_minutes_range_vi(lower_min: int, upper_min: int) -> str:
    def _one(m: int) -> str:
        hours, mins = divmod(max(0, m), 60)
        if hours == 0:
            return f"{mins} phút"
        if mins == 0:
            return f"{hours} giờ"
        return f"{hours} giờ {mins:02d} phút"

    if lower_min == upper_min:
        return _one(lower_min)
    return f"{_one(lower_min)} – {_one(upper_min)}"


def _add_clock(start_clock: str, add_minutes: int) -> str | None:
    parts = start_clock.split(":")
    if len(parts) != 2:
        return None
    total = int(parts[0]) * 60 + int(parts[1]) + add_minutes
    if total >= 24 * 60:
        return None
    return f"{total // 60:02d}:{total % 60:02d}"


def transit_stage_windows(
    origin_coords: tuple[float, float],
    dest_coords: tuple[float, float],
    mode: str,
    road_reference: RouteEstimate | None = None,
) -> tuple[int, int, int, int, int]:
    """Return (est_km, boarding_min, low_transit_min, high_transit_min, egress_min)."""
    straight_km = haversine_km(origin_coords, dest_coords)
    est_km = (
        road_reference.distance_meters // 1000
        if road_reference is not None
        else max(1, round(straight_km * 1.25))
    )
    if mode == "coach":
        boarding_min = 25
        low_m = (
            road_reference.duration_minutes.lower + 15
            if road_reference is not None
            else max(25, round(est_km * 1.1))
        )
        high_m = (
            road_reference.duration_minutes.upper + 35
            if road_reference is not None
            else max(low_m + 15, round(est_km * 1.35))
        )
        egress_min = 5
    elif mode == "train":
        boarding_min = 30
        low_m = max(60, round(est_km / 52 * 60))
        high_m = max(low_m + 20, round(est_km / 42 * 60))
        egress_min = 10
    elif mode == "flight":
        boarding_min = 90
        if straight_km < 260:
            low_m, high_m = 45, 75
            egress_min = 20
        else:
            air_min = round(straight_km / 700 * 60) + 15
            low_m = max(60, air_min)
            high_m = low_m + 20
            egress_min = 25
    else:
        boarding_min = 0
        low_m = (
            road_reference.duration_minutes.lower + 10
            if road_reference is not None
            else max(20, round(est_km * 1.25))
        )
        high_m = (
            road_reference.duration_minutes.upper + 30
            if road_reference is not None
            else max(low_m + 15, round(est_km * 1.55))
        )
        egress_min = 0
    return est_km, boarding_min, low_m, high_m, egress_min


def estimate_intercity_reference_minutes(
    origin_coords: tuple[float, float],
    dest_coords: tuple[float, float],
    mode: str,
    road_reference: RouteEstimate | None = None,
) -> tuple[int, int, int]:
    """Return (est_km, low_minutes, high_minutes) for unrouted intercity transport modes."""
    est_km, _, low_m, high_m, _ = transit_stage_windows(
        origin_coords, dest_coords, mode, road_reference=road_reference
    )
    return est_km, low_m, high_m


def _clock_to_minutes(clock: str) -> int | None:
    parts = clock.split(":")
    if len(parts) != 2:
        return None
    return int(parts[0]) * 60 + int(parts[1])


def _minutes_to_clock(minutes: int) -> str | None:
    if minutes < 0 or minutes >= 24 * 60:
        return None
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def build_projected_day_schedule_note(
    *,
    day_stops: list,
    day_legs: list,
    origin: ResolvedPlaceV2,
    destination: ResolvedPlaceV2,
    mode: str,
    day_start: str,
    road_reference: RouteEstimate | None,
    trip_type: str = "round_trip",
) -> str | None:
    """Build a transparent Day-1 projected clock overview matching E-TRANSPORT-HUB."""
    start_m = _clock_to_minutes(day_start)
    if start_m is None or not day_stops:
        return None
    _, boarding, low_m, high_m, egress = transit_stage_windows(
        origin.coordinates, destination.coordinates, mode, road_reference=road_reference
    )
    mid_transit = (low_m + high_m) // 2
    clock = start_m + boarding + mid_transit + egress
    orig_hub = resolve_hub(
        vi_place_display_name(origin.name),
        origin.province,
        mode,
        partner_coords=destination.coordinates,
    )
    dest_hub = resolve_hub(
        vi_place_display_name(destination.name),
        destination.province,
        mode,
        partner_coords=origin.coordinates,
    )
    leg_by_from = {leg.from_stop_id: leg for leg in day_legs}
    segments: list[str] = []
    seen_unrouted_intercity = False
    dest_display = vi_place_display_name(destination.name)
    last_idx = len(day_stops) - 1
    for idx, stop in enumerate(day_stops):
        if stop.kind == "origin_anchor" and not seen_unrouted_intercity:
            seen_unrouted_intercity = True
            dep_ref = _minutes_to_clock(start_m + boarding)
            if mode == "flight" and dep_ref:
                segments.append(
                    f"{day_start} có mặt làm thủ tục tại {orig_hub.hub_name} (cất cánh ~{dep_ref})"
                )
            elif mode in ("coach", "train") and dep_ref:
                action = "xe xuất bến" if mode == "coach" else "tàu chạy"
                segments.append(
                    f"{day_start} có mặt tại {orig_hub.hub_name} ({action} ~{dep_ref})"
                )
            else:
                segments.append(f"{day_start} xuất phát")
            continue
        arr_clock = _minutes_to_clock(clock)
        if not arr_clock:
            break
        if stop.kind == "destination_anchor":
            if idx == last_idx and trip_type == "one_way":
                segments.append(f"~{arr_clock} kết thúc hành trình tại trung tâm {dest_display}")
            elif mode == "flight":
                segments.append(f"~{arr_clock} rời {dest_hub.hub_name}")
            elif mode in ("coach", "train"):
                segments.append(f"~{arr_clock} tới {dest_hub.hub_name}")
            else:
                segments.append(f"~{arr_clock} đến khu vực {dest_display}")
        elif stop.kind == "stay_area_anchor":
            segments.append(f"~{arr_clock} nhận phòng lưu trú")
        elif stop.visit_minutes > 0:
            dep_clock = _minutes_to_clock(clock + stop.visit_minutes)
            label = (
                "nghỉ giải lao & ăn nhẹ"
                if stop.kind == "break" and stop.name.startswith("Nghỉ giải lao")
                else ("nghỉ trưa" if stop.kind == "break" else stop.name)
            )
            if dep_clock:
                segments.append(f"~{arr_clock}–{dep_clock} {label}")
            else:
                segments.append(f"~{arr_clock} {label}")
            clock += stop.visit_minutes
        leg = leg_by_from.get(stop.stop_id)
        if leg and leg.duration_minutes_range is not None:
            clock += leg.duration_minutes_range.upper + leg.buffer_minutes
    if len(segments) < 2:
        return None
    caveat = (
        "giờ thực tế phụ thuộc tốc độ chạy xe và dừng nghỉ."
        if mode == "motorbike"
        else "giờ thực tế phụ thuộc chuyến xe/tàu/bay bạn đặt."
    )
    return (
        f"Khung giờ dự kiến tham khảo Ngày 1 (bắt đầu từ {day_start}): "
        + " → ".join(segments)
        + f" ({caveat})"
    )


def estimate_reference_transit_guide(
    *,
    origin: ResolvedPlaceV2,
    destination: ResolvedPlaceV2,
    same_place: bool,
    transport: TransportSelection,
    intercity_label: str | None,
    local_label: str | None,
    day_start: str,
    outbound_dep: str | None,
    outbound_arr: str | None,
    outbound_distance_m: int | None,
    return_dep: str | None,
    return_arr: str | None,
    road_reference: RouteEstimate | None,
    trip_type: str,
) -> str:
    """Generate a crystal-clear Vietnamese transport, hub, and timing guidance note."""
    ic_mode = transport.intercity.selected_mode
    lc_mode = transport.local.selected_mode
    ic_vi = vi_mode_label(ic_mode, intercity_label)
    lc_vi = vi_mode_label(lc_mode, local_label)
    orig_name = vi_place_display_name(origin.name)
    dest_name = vi_place_display_name(destination.name)

    if same_place:
        return (
            f"Di chuyển hoàn toàn nội vùng tại {dest_name} bằng {lc_vi}; "
            f"xuất phát lúc {day_start} theo khung giờ từng điểm dừng bên dưới."
        )

    orig_hub = resolve_hub(
        orig_name, origin.province, ic_mode, partner_coords=destination.coordinates
    )
    dest_hub = resolve_hub(
        dest_name, destination.province, ic_mode, partner_coords=origin.coordinates
    )

    if transport.intercity.route_support == "supported" and outbound_dep and outbound_arr:
        km_txt = f" (~{outbound_distance_m // 1000} km)" if outbound_distance_m else ""
        ret_txt = (
            f" Chiều về dự kiến {return_dep} → {return_arr}."
            if trip_type == "round_trip" and return_dep and return_arr
            else ""
        )
        return (
            f"Liên tỉnh bằng {ic_vi}: {orig_hub.hub_name} → {dest_hub.hub_name}{km_txt}, "
            f"khung giờ đi dự kiến {outbound_dep} → {outbound_arr}.{ret_txt} "
            f"Tại {dest_name}, di chuyển giữa các điểm bằng {lc_vi}."
        )

    straight_km = haversine_km(origin.coordinates, destination.coordinates)
    est_km, boarding, low_m, high_m, egress = transit_stage_windows(
        origin.coordinates, destination.coordinates, ic_mode, road_reference=road_reference
    )
    mid_transit = (low_m + high_m) // 2
    dur_text = _format_minutes_range_vi(low_m, high_m)

    if ic_mode == "motorbike":
        proj_low = _add_clock(day_start, low_m)
        proj_high = _add_clock(day_start, high_m)
        proj_mid = _add_clock(day_start, mid_transit)
        proj_txt = (
            f" Nếu xuất phát khoảng {day_start}, dự kiến đến {dest_hub.hub_name} "
            f"vào ~{proj_mid} (khoảng {proj_low}–{proj_high})."
            if proj_low and proj_high and proj_mid
            else ""
        )
        return (
            f"Liên tỉnh bằng Xe máy: {orig_hub.hub_name} → {dest_hub.hub_name} "
            f"(~{est_km} km đường bộ). Thời gian chạy xe ước tính khoảng {dur_text} "
            f"tùy mật độ giao thông và điểm dừng nghỉ.{proj_txt} "
            f"Chủ động kiểm tra xe, nhiên liệu và an toàn dọc đường. "
            f"Tại {dest_name}, di chuyển giữa các điểm tham quan bằng {lc_vi}."
        )

    dep_clock = _add_clock(day_start, boarding)
    arr_exit_clock = _add_clock(day_start, boarding + mid_transit + egress)
    if ic_mode == "flight":
        lead_desc = f"làm thủ tục trước {boarding} phút + ~{egress} phút nhận hành lý"
        proj_txt = (
            f" Nếu có mặt làm thủ tục từ {day_start} (cất cánh dự kiến ~{dep_clock}), "
            f"dự kiến rời sân bay đến lúc ~{arr_exit_clock}."
            if dep_clock and arr_exit_clock
            else ""
        )
        short_note = (
            f" Lưu ý: cự ly chim bay chỉ ~{round(straight_km)} km nên có thể ít/không có đường bay thương mại thẳng."
            if straight_km < 260
            else ""
        )
    elif ic_mode == "coach":
        lead_desc = f"có mặt tại bến trước ~{boarding} phút"
        proj_txt = (
            f" Nếu có mặt tại bến từ {day_start} (xe chạy dự kiến ~{dep_clock}), "
            f"dự kiến tới {dest_hub.hub_name} lúc ~{arr_exit_clock}."
            if dep_clock and arr_exit_clock
            else ""
        )
        short_note = ""
    elif ic_mode == "train":
        lead_desc = f"có mặt tại ga trước ~{boarding} phút"
        proj_txt = (
            f" Nếu có mặt tại ga từ {day_start} (tàu chạy dự kiến ~{dep_clock}), "
            f"dự kiến tới {dest_hub.hub_name} lúc ~{arr_exit_clock}."
            if dep_clock and arr_exit_clock
            else ""
        )
        short_note = ""
    else:
        lead_desc = "chủ động kiểm tra giờ xuất phát"
        proj_txt = ""
        short_note = ""

    ret_guide = ""
    if trip_type == "round_trip" and return_dep:
        ret_start_m = _clock_to_minutes(return_dep)
        if ret_start_m is not None:
            ret_run = _minutes_to_clock(ret_start_m + boarding)
            ret_end = _minutes_to_clock(ret_start_m + boarding + mid_transit + egress)
            if ret_run and ret_end:
                if ic_mode == "flight":
                    ret_guide = (
                        f" Chiều về: dự kiến có mặt làm thủ tục tại {dest_hub.hub_name} lúc {return_dep} "
                        f"(cất cánh ~{ret_run}, về tới {orig_hub.hub_name} ~{ret_end})."
                    )
                elif ic_mode == "coach":
                    ret_guide = (
                        f" Chiều về: có mặt tại {dest_hub.hub_name} lúc {return_dep} "
                        f"(xe xuất bến ~{ret_run}, dự kiến về tới {orig_hub.hub_name} ~{ret_end})."
                    )
                elif ic_mode == "train":
                    ret_guide = (
                        f" Chiều về: có mặt tại {dest_hub.hub_name} lúc {return_dep} "
                        f"(tàu chạy ~{ret_run}, dự kiến về tới {orig_hub.hub_name} ~{ret_end})."
                    )

    transfer_notes = ". ".join(
        note.strip().rstrip(".") for note in (orig_hub.hub_note, dest_hub.hub_note) if note
    )
    note_suffix = f" Lưu ý điểm đón/trả: {transfer_notes}." if transfer_notes else ""
    carrier_prefix = (
        f"Thời gian di chuyển ước tính tham khảo {dur_text}"
        if ic_mode == "other"
        else f"Hệ thống chưa nối lịch vé trực tuyến của hãng; thời gian di chuyển ước tính {dur_text} ({lead_desc})"
    )

    return (
        f"Liên tỉnh bằng {ic_vi}: {orig_hub.hub_name} → {dest_hub.hub_name} (~{est_km} km đường bộ tham khảo). "
        f"{carrier_prefix}.{proj_txt}{ret_guide}{short_note}{note_suffix} "
        f"Tại {dest_name}, di chuyển giữa các điểm tham quan bằng {lc_vi}."
    )


def build_practical_trip_tips(
    *,
    destination_name: str,
    intercity_mode: str,
    local_mode: str,
    scheduled_poi_names: list[str],
    day1_end_clock: int | None,
    day_start: str | None = None,
) -> str | None:
    """Return practical Vietnam traveler tips (parking, early floating market, evening ideas)."""
    dest_norm = normalize(vi_place_display_name(destination_name))
    poi_norm = " | ".join(normalize(n) for n in scheduled_poi_names)
    tips: list[str] = []

    if "cho noi cai rang" in poi_norm:
        if day_start and day_start <= "06:30":
            tips.append(
                f"Mẹo đi Chợ nổi Cái Răng: Giờ khởi hành {day_start} rất phù hợp để ra bến tàu "
                "kịp khung giờ chợ họp sung nhất (05:30–07:30 sáng)."
            )
        else:
            tips.append(
                "Mẹo đi Chợ nổi Cái Răng: Chợ họp sung nhất từ 05:30–07:30 sáng "
                f"(lịch hiện đang khởi hành từ {day_start or '08:00'}). Bạn có thể bấm nút "
                "'Đổi xuất phát sớm 05:30' ở điểm Chợ nổi bên dưới hoặc chỉnh Giờ bắt đầu ngày thành 05:30."
            )
    if "hoi an" in dest_norm and intercity_mode == "motorbike" and local_mode == "walk":
        tips.append(
            "Lưu ý gửi xe tại Hội An: Phố cổ cấm xe máy theo khung giờ đi bộ; nên gửi xe tại bãi giữ xe "
            "rìa phố cổ (đường Phan Chu Trinh / Trần Hưng Đạo) trước khi dạo bộ."
        )
    if day1_end_clock is not None and day1_end_clock <= 16 * 60:
        if "ninh binh" in dest_norm:
            tips.append(
                "Gợi ý buổi tối Ngày 1: Sau khi nhận phòng có thể dạo Phố cổ Hoa Lư / Hồ Kỳ Lân hoặc "
                "thưởng thức đặc sản dê núi, cơm cháy Ninh Bình."
            )
        elif "can tho" in dest_norm:
            tips.append(
                "Gợi ý buổi tối Ngày 1: Tự do dạo Bến Ninh Kiều, cầu đi bộ và chợ đêm Ninh Kiều."
            )
        elif "da nang" in dest_norm:
            tips.append(
                "Gợi ý buổi tối: Cầu Rồng phun lửa/nước lúc 21:00 tối Thứ Sáu, Thứ Bảy và Chủ Nhật."
            )
    return " ".join(tips) if tips else None
