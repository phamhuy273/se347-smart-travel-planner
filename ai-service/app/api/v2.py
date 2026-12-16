"""/api/v2 routes (api-contract-v1.md): capabilities, place search and plans."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.core.budget import request_scope
from app.models.contracts_v2 import (
    CapabilitiesResponse,
    PlanRequestV2,
    PlanResponseV2,
    PublicPlaceText,
    SearchResponseV2,
)

router = APIRouter(prefix="/api/v2", tags=["v2"])

# Vietnamese hints for INVALID_INPUT, keyed by the first field of the error location.
FIELD_HINTS = {
    "q": "Nhập tên địa danh công cộng, không nhập địa chỉ riêng hoặc thông tin liên hệ.",
    "origin": "Điểm xuất phát cần tên địa danh công cộng dài 2–120 ký tự.",
    "destination": "Điểm đến cần tên địa danh công cộng dài 2–120 ký tự.",
    "trip_type": "Loại chuyến phải là round_trip hoặc one_way.",
    "days": "Số ngày phải là số nguyên từ 1 đến 5.",
    "travelers": "Số người phải là số nguyên từ 1 đến 10.",
    "budget_vnd": "Ngân sách phải là số nguyên VND lớn hơn 0.",
    "preference_note": "Ghi chú tối đa 300 ký tự. Bỏ thông tin liên hệ, địa chỉ riêng và liên kết.",
    "interests": "Sở thích tối đa 5 mục, không trùng, thuộc danh sách hỗ trợ.",
    "transport": "Phương tiện không hợp lệ; 'other' cần nhãn 2–40 ký tự, không chứa liên hệ.",
    "constraints": "Khung giờ HH:mm (bắt đầu trước kết thúc), giới hạn di chuyển 30–720 phút, "
    "buffer 0–60 phút, nghỉ 0–180 phút.",
    "cost_preferences": "Số người/phòng 1–4, số bữa/người/ngày 1–3.",
    "price_assumptions": "Giá giả định cần cận nguyên ≥ 0, lower ≤ upper và mô tả 2–200 ký tự.",
    "start_date": "Ngày bắt đầu phải theo dạng YYYY-MM-DD và ngày cuối chuyến không được "
    "vượt quá 9999-12-31.",
}


def field_errors(errors: list[dict]) -> list[dict[str, str]]:
    result = []
    for item in errors:
        loc = [str(part) for part in item["loc"] if part != "body"]
        field = ".".join(loc) or "body"
        hint = FIELD_HINTS.get(loc[0]) if loc else None
        result.append({"field": field, "message": hint or "Giá trị không hợp lệ."})
    return result


@router.get("/capabilities", response_model=CapabilitiesResponse)
def capabilities(request: Request) -> CapabilitiesResponse:
    catalog = request.app.state.catalog_v2
    intercity, local = catalog.capabilities()
    return CapabilitiesResponse(
        supports_pace=catalog.data_mode == "live",
        supports_preference_note=True,
        supports_gemini_preferences=getattr(request.app.state, "preference_interpreter", None) is not None,
        supports_extra_activity=catalog.data_mode == "live",
        data_mode=catalog.data_mode,
        checked_at=datetime.now(UTC),
        intercity_modes=intercity,
        local_modes=local,
        providers=getattr(request.app.state, "provider_statuses", []),
    )


@router.get("/places/search", response_model=SearchResponseV2)
def search_places(
    request: Request,
    q: Annotated[PublicPlaceText, Query()],
    limit: int = Query(default=5, ge=1, le=10),
) -> SearchResponseV2:
    catalog = request.app.state.catalog_v2
    with request_scope():
        places = catalog.search(q, limit=limit)
    source_ids = {source_id for place in places for source_id in place.source_ids}
    return SearchResponseV2(
        data_mode=catalog.data_mode, places=places, sources=catalog.sources(source_ids)
    )


@router.post("/plans", response_model=PlanResponseV2)
def create_plan(plan: PlanRequestV2, request: Request) -> PlanResponseV2:
    # Admission (<= 2 in flight -> else 429) then one budget for the whole plan, never reset.
    admission = getattr(request.app.state, "admission", None) or getattr(
        request.app.state, "admission_v2", None
    )
    if admission is not None:
        slot = admission.admit() if hasattr(admission, "admit") else admission.acquire_slot()
        with slot, request_scope():
            return request.app.state.plan_builder_v2.plan(
                plan, request_id=request.state.request_id
            )
    with request_scope():
        return request.app.state.plan_builder_v2.plan(plan, request_id=request.state.request_id)
