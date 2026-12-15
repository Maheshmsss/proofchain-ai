
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.app.auth.proxy import is_trusted_proxy
from backend.app.auth.redis_store import SharedStoreUnavailableError
from backend.app.core.config import (
    ALLOWED_HEADERS,
    ALLOWED_METHODS,
    get_allowed_hosts,
    get_allowed_origins,
    get_app_env,
    get_cookie_samesite,
    get_cookie_secure,
    get_enable_docs,
    get_force_https,
    is_production,
)
from backend.app.database.session import get_engine

from backend.app.api.routes.customers import router as customer_router
from backend.app.api.routes.invoices import router as invoice_router
from backend.app.api.routes.payments import router as payment_router
from backend.app.api.routes.deliveries import router as delivery_router
from backend.app.api.routes.purchase_orders import router as purchase_order_router
from backend.app.api.routes.documents import router as document_router
from backend.app.api.routes.investigations import router as investigation_router
from backend.app.api.routes.reports import router as report_router
from backend.app.api.routes import audit_logs
from backend.app.api.routes.reconciliation import router as reconciliation_router
from backend.app.api.routes.missing_proof import router as missing_proof_router
from backend.app.api.routes.evidence_graph import router as evidence_graph_router
from backend.app.api.routes.auth import router as auth_router
from backend.app.api.routes.ai_extraction import router as ai_extraction_router
from backend.app.api.routes.evidence_search import router as evidence_search_router
from backend.app.api.routes.ai_summaries import router as ai_summaries_router
from backend.app.api.routes.anomalies import router as anomalies_router
from backend.app.api.routes.ai_evaluation import router as ai_evaluation_router


def _effective_scheme(request: Request) -> str:
    peer_host = request.client.host if request.client else ""
    if is_trusted_proxy(peer_host):
        forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        if forwarded_proto in {"http", "https"}:
            return forwarded_proto
    return request.url.scheme.lower()


def create_app() -> FastAPI:
    allowed_origins = list(get_allowed_origins())
    if is_production() and "*" in allowed_origins:
        raise RuntimeError(
            "Wildcard CORS origin '*' is not permitted when credentials are enabled in production."
        )
    if get_cookie_samesite() == "none" and not get_cookie_secure():
        raise RuntimeError(
            "PROOFCHAIN_COOKIE_SAMESITE=none requires PROOFCHAIN_COOKIE_SECURE=true; "
            "browsers reject SameSite=None cookies without Secure."
        )

    enable_docs = get_enable_docs()
    application = FastAPI(
        title="ProofChain AI",
        description="AI-powered payment recovery and evidence intelligence system",
        version="1.0.0",
        docs_url="/docs" if enable_docs else None,
        redoc_url="/redoc" if enable_docs else None,
        openapi_url="/openapi.json" if enable_docs else None,
    )

    @application.middleware("http")
    async def security_and_https_middleware(request: Request, call_next):
        scheme = _effective_scheme(request)
        force_https = get_force_https()
        if force_https and scheme != "https":
            https_url = request.url.replace(scheme="https")
            redirect = RedirectResponse(url=str(https_url), status_code=307)
            redirect.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            return redirect

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if request.url.path.startswith("/auth/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if force_https or scheme == "https":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    application.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=list(ALLOWED_METHODS),
        allow_headers=list(ALLOWED_HEADERS),
    )
    # Added after CORS so the host allow-list runs before origin handling.
    application.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=list(get_allowed_hosts()),
        www_redirect=False,
    )

    @application.exception_handler(SharedStoreUnavailableError)
    async def shared_store_unavailable_handler(
        request: Request, exc: SharedStoreUnavailableError
    ):
        # Fail closed: if revocation/rate-limit state is unavailable, do not
        # serve protected work. The caller receives a retryable 503.
        return JSONResponse(
            status_code=503,
            content={"detail": "Shared security store is unavailable. Please retry later."},
        )

    @application.get("/")
    def home():
        return {
            "message": "Welcome to ProofChain AI!",
            "status": "Application is running",
        }

    @application.get("/health", tags=["System"])
    def health():
        """Liveness endpoint that does not require SQL Server connectivity."""
        return {"status": "ok", "environment": get_app_env()}

    @application.get("/ready", tags=["System"])
    def readiness():
        """Readiness endpoint that verifies the configured database connection."""
        try:
            with get_engine().connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse(
                status_code=503,
                content={
                    "status": "not_ready",
                    "database": "unavailable",
                    "detail": "Database connection unavailable. Check server configuration and logs.",
                },
            )
        return {"status": "ready", "database": "available"}

    # Register API routers
    application.include_router(customer_router)
    application.include_router(invoice_router)
    application.include_router(payment_router)
    application.include_router(delivery_router)
    application.include_router(purchase_order_router)
    application.include_router(document_router)
    application.include_router(investigation_router)
    application.include_router(report_router)
    application.include_router(audit_logs.router)
    application.include_router(reconciliation_router)
    application.include_router(missing_proof_router)
    application.include_router(evidence_graph_router)
    application.include_router(auth_router)
    application.include_router(ai_extraction_router)
    application.include_router(evidence_search_router)
    application.include_router(ai_summaries_router)
    application.include_router(anomalies_router)
    application.include_router(ai_evaluation_router)

    return application


app = create_app()
