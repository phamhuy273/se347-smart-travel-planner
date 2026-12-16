"""FastAPI entry point with explicit fixture/live separation."""

from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.adapters.gemini import GeminiTextModel
from app.adapters.http import ProviderHttp
from app.adapters.ors import OrsCatalog
from app.adapters.scooter import ScooterRouter
from app.agents.coordinator_v2 import (
    CoordinatorPlanServiceV2,
    LLMPlannerPortV2,
    RAGRetrieverPortV2,
)
from app.agents.draft_plan_v2 import PlanBuilderV2
from app.agents.llm_planner_v2 import LLMPlanningAgentV2, TextModelPlanningClient
from app.agents.planning_graph import PlanService
from app.agents.preference_interpreter import PreferenceInterpreter
from app.api import v2
from app.config import Settings
from app.core.admission_v2 import PlanAdmissionController
from app.core.budget_v2 import CostCatalog
from app.core.catalog_v2 import FixtureCatalog, PlaceCatalog, UnconfiguredLiveCatalog
from app.core.errors import ApiError
from app.core.live_reference_costs import LiveReferenceCostCatalog
from app.core.providers import FixturePlacesProvider, PlacesProvider, UnconfiguredLiveProvider
from app.core.text_model import DisabledTextModel, TextModel
from app.models.contracts import PlanRequest, PlanResponse, SearchResponse
from app.models.contracts_v2 import ProviderStatus
from app.safe_logging import configure_safe_http_logging
from app.services.rag_fts5_v2 import SqliteFts5RagRetriever


def _error_body(code: str, message: str, request_id: str, retryable: bool, details: dict):
    return {
        "error": {"code": code, "message": message, "retryable": retryable, "details": details},
        "request_id": request_id,
    }


def create_app(
    *,
    settings: Settings | None = None,
    provider: PlacesProvider | None = None,
    catalog_v2: PlaceCatalog | None = None,
    cost_catalog_v2: CostCatalog | None = None,
    plan_builder_v2: PlanBuilderV2 | None = None,
    admission_v2: PlanAdmissionController | None = None,
    llm_planner: LLMPlannerPortV2 | None = None,
    rag_retriever: RAGRetrieverPortV2 | None = None,
    text_model: TextModel | None = None,
) -> FastAPI:
    """plan_builder_v2 lets the Coordinator flow replace the draft builder without route changes.

    Live adapters are built only when their key is set; otherwise the fail-closed ports stay.
    """
    configure_safe_http_logging()
    settings = settings or Settings.from_env()
    clients: list[httpx.Client] = []

    def provider_http(name: str, headers: dict[str, str]) -> ProviderHttp:
        client = httpx.Client(
            headers=headers,
            follow_redirects=False,
            transport=httpx.HTTPTransport(retries=2),
        )
        clients.append(client)
        return ProviderHttp(name, client, timeout_seconds=settings.provider_timeout_seconds)

    if provider is None:
        provider = (
            FixturePlacesProvider()
            if settings.data_mode == "fixture"
            else UnconfiguredLiveProvider()
        )
    if settings.data_mode == "live" and isinstance(provider, FixturePlacesProvider):
        raise ValueError("Fixture provider cannot be used in live mode")
    if catalog_v2 is None:
        if settings.data_mode == "fixture":
            catalog_v2 = FixtureCatalog()
        elif settings.ors_api_key:
            catalog_v2 = OrsCatalog(
                provider_http("openrouteservice", {"Authorization": settings.ors_api_key}),
                base_url=settings.ors_base_url,
                enable_regional_highlights=True,
                enable_trip_matrix=settings.enable_trip_matrix,
                scooter=ScooterRouter(provider_http("valhalla", {
                    "X-Client-Id": "TripPlanner-SE347-local",
                    "User-Agent": "TripPlanner-SE347/1.0",
                }), settings.scooter_url) if settings.scooter_url else None,
            )
        else:
            catalog_v2 = UnconfiguredLiveCatalog()
    if text_model is None:
        # Fixture mode never calls live providers, so the model stays disabled there.
        text_model = (
            GeminiTextModel(
                provider_http("gemini", {"x-goog-api-key": settings.gemini_api_key}),
                model=settings.gemini_model,
            )
            if settings.gemini_api_key and settings.data_mode == "live"
            else DisabledTextModel()
        )
    if settings.data_mode == "live" and isinstance(catalog_v2, FixtureCatalog):
        raise ValueError("Fixture catalog cannot be used in live mode")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        for client in clients:
            client.close()

    app = FastAPI(title="SE214 Travel Planner API", version="0.1.0", lifespan=lifespan)
    if settings.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.allowed_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
            expose_headers=["X-Request-ID", "Retry-After"],
        )
    app.state.provider = provider
    app.state.service = PlanService(provider, data_mode=settings.data_mode)
    app.state.data_mode = settings.data_mode
    app.state.catalog_v2 = catalog_v2
    app.state.text_model = text_model
    active_llm_planner = (
        llm_planner
        if llm_planner is not None
        else (
            LLMPlanningAgentV2(catalog_v2, TextModelPlanningClient(text_model))
            if not isinstance(text_model, DisabledTextModel)
            else None
        )
    )
    active_rag = (
        rag_retriever
        if rag_retriever is not None
        else SqliteFts5RagRetriever.from_default_dev_corpus()
    )
    active_cost_catalog = (
        cost_catalog_v2
        if cost_catalog_v2 is not None
        else (LiveReferenceCostCatalog() if settings.data_mode == "live" else None)
    )
    app.state.preference_interpreter = (
        PreferenceInterpreter(text_model)
        if settings.enable_preference_interpreter and settings.data_mode == "live"
        and not isinstance(text_model, DisabledTextModel) and plan_builder_v2 is None else None
    )
    app.state.plan_builder_v2 = plan_builder_v2 or CoordinatorPlanServiceV2(
        catalog_v2,
        cost_catalog=active_cost_catalog,
        max_pois_per_day=3,
        llm_planner=active_llm_planner,
        preference_interpreter=app.state.preference_interpreter,
        rag_retriever=active_rag,
    )
    controller = admission_v2 or PlanAdmissionController(max_concurrent_plans=2)
    app.state.admission_v2 = controller
    app.state.admission = controller
    app.state.provider_statuses = [
        ProviderStatus(
            name="openrouteservice",
            kinds=["geocoding", "poi", "route"],
            status="configured" if isinstance(catalog_v2, OrsCatalog) else "unavailable",
        ),
        ProviderStatus(
            name="gemini",
            kinds=["text_model"],
            status="unavailable" if isinstance(text_model, DisabledTextModel) else "configured",
        ),
    ]

    @app.middleware("http")
    async def request_identity(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError):
        headers = error.headers or None
        return JSONResponse(
            status_code=error.status_code,
            content=_error_body(
                error.code,
                error.message,
                request.state.request_id,
                error.retryable,
                error.details,
            ),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        fields = [".".join(str(part) for part in item["loc"]) for item in error.errors()]
        details: dict = {"fields": fields}
        if request.url.path.startswith(v2.router.prefix):
            details["field_errors"] = v2.field_errors(error.errors())
        return JSONResponse(
            status_code=422,
            content=_error_body(
                "INVALID_INPUT",
                "Dữ liệu yêu cầu không hợp lệ. Hãy kiểm tra các trường được liệt kê.",
                request.state.request_id,
                False,
                details,
            ),
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception):
        # Do not send exception text: upstream payloads can contain credentials or user input.
        return JSONResponse(
            status_code=500,
            content=_error_body(
                "INTERNAL_ERROR",
                "Máy chủ gặp lỗi nội bộ. Vui lòng thử lại sau.",
                request.state.request_id,
                False,
                {},
            ),
        )

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/api/v1/places/search", response_model=SearchResponse)
    def search_places(
        request: Request,
        q: str = Query(min_length=2, max_length=120),
        limit: int = Query(default=5, ge=1, le=10),
    ) -> SearchResponse:
        if len(q.strip()) < 2:
            raise ApiError(422, "INVALID_INPUT", "Từ khóa tìm kiếm phải có ít nhất 2 ký tự.")
        places, sources = request.app.state.provider.search(q.strip(), limit=limit)
        return SearchResponse(data_mode=request.app.state.data_mode, places=places, sources=sources)

    @app.post("/api/v1/plans", response_model=PlanResponse)
    def create_plan(plan: PlanRequest, request: Request) -> PlanResponse:
        return request.app.state.service.plan(plan, request_id=request.state.request_id)

    app.include_router(v2.router)
    return app


app = create_app()
