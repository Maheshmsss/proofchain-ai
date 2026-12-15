
import os
from pathlib import Path

# Project root directory
BASE_DIR = Path(__file__).resolve().parents[3]

# Folder where uploaded documents will be stored. Keep the development default
# for backwards compatibility, but allow deployment environments to provide a
# dedicated persistent volume.
UPLOAD_DIR = Path(
    os.getenv("PROOFCHAIN_UPLOAD_DIR", str(BASE_DIR / "backend" / "app" / "uploads"))
).resolve()

# Maximum allowed file size: 10 MB
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_EXTRACTED_ARCHIVE_SIZE = 50 * 1024 * 1024
MAX_ARCHIVE_FILES = 500
MAX_ARCHIVE_RATIO = 100
MAX_IMAGE_PIXELS = 25_000_000

APP_ENV = os.getenv("PROOFCHAIN_ENV", "development").strip().lower()
DATABASE_SERVER = os.getenv("PROOFCHAIN_DB_SERVER", "localhost")
DATABASE_NAME = os.getenv("PROOFCHAIN_DB_NAME", "ProofChainAI")
DATABASE_DRIVER = os.getenv("PROOFCHAIN_DB_DRIVER", "ODBC Driver 18 for SQL Server")
DATABASE_TRUSTED_CONNECTION = os.getenv(
    "PROOFCHAIN_DB_TRUSTED_CONNECTION", "yes"
).strip().lower() in {"1", "true", "yes"}
DATABASE_USERNAME = os.getenv("PROOFCHAIN_DB_USERNAME")
DATABASE_PASSWORD = os.getenv("PROOFCHAIN_DB_PASSWORD")
DATABASE_POOL_SIZE = int(os.getenv("PROOFCHAIN_DB_POOL_SIZE", "5"))
DATABASE_MAX_OVERFLOW = int(os.getenv("PROOFCHAIN_DB_MAX_OVERFLOW", "10"))
DATABASE_POOL_RECYCLE = int(os.getenv("PROOFCHAIN_DB_POOL_RECYCLE", "1800"))
DATABASE_POOL_TIMEOUT = int(os.getenv("PROOFCHAIN_DB_POOL_TIMEOUT", "30"))

DEFAULT_ALLOWED_ORIGINS = (
    "http://127.0.0.1:5500",
    "http://localhost:5500",
)
ALLOWED_ORIGINS = tuple(
    origin.strip()
    for origin in os.getenv(
        "PROOFCHAIN_ALLOWED_ORIGINS", ",".join(DEFAULT_ALLOWED_ORIGINS)
    ).split(",")
    if origin.strip()
)
ALLOWED_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
ALLOWED_HEADERS = ("Authorization", "Content-Type", "Accept", "X-Requested-With")

# Allowed document extensions
ALLOWED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
    ".tif",
    ".tiff",
    ".xlsx",
    ".csv",
    ".docx",
    ".txt",
}

MAX_FILE_SIZE = int(os.getenv("PROOFCHAIN_MAX_UPLOAD_SIZE", str(MAX_FILE_SIZE)))


def get_groq_api_key() -> str:
    return os.getenv("GROQ_API_KEY", "").strip()


def get_groq_model() -> str:
    return os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()


def get_embedding_model() -> str:
    return os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2").strip()


def get_vector_store_type() -> str:
    return os.getenv("VECTOR_STORE_TYPE", "local").strip().lower()


def get_vector_store_path() -> Path:
    return Path(os.getenv("VECTOR_STORE_PATH", str(BASE_DIR / "data" / "vectors"))).resolve()


def get_chunk_size() -> int:
    return max(100, int(os.getenv("CHUNK_SIZE", "900")))


def get_chunk_overlap() -> int:
    return max(0, min(get_chunk_size() // 2, int(os.getenv("CHUNK_OVERLAP", "120"))))


def get_top_k() -> int:
    return max(1, min(50, int(os.getenv("TOP_K", "5"))))


def get_ai_timeout() -> float:
    return max(1.0, float(os.getenv("AI_REQUEST_TIMEOUT", "30")))


def get_ai_max_tokens() -> int:
    return max(64, int(os.getenv("AI_MAX_TOKENS", "1200")))


def get_document_processing_timeout() -> float:
    return max(1.0, float(os.getenv("DOCUMENT_PROCESSING_TIMEOUT", "120")))


def get_app_env() -> str:
    return os.getenv("PROOFCHAIN_ENV", APP_ENV).strip().lower()


def is_production() -> bool:
    return get_app_env() == "production"


def get_redis_url() -> str:
    return os.getenv("PROOFCHAIN_REDIS_URL", "").strip()


def get_revocation_backend() -> str:
    return os.getenv("PROOFCHAIN_REVOCATION_BACKEND", "auto").strip().lower()


def get_db_encrypt() -> bool:
    return os.getenv("PROOFCHAIN_DB_ENCRYPT", "yes").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def get_db_trust_server_certificate() -> bool:
    raw = os.getenv("PROOFCHAIN_DB_TRUST_SERVER_CERTIFICATE", "").strip().lower()
    if not raw:
        return not is_production()
    return raw in {"1", "true", "yes"}


def get_db_host_name_in_cert() -> str:
    return os.getenv("PROOFCHAIN_DB_HOST_NAME_IN_CERT", "").strip()


def get_allowed_origins() -> tuple[str, ...]:
    raw = os.getenv("PROOFCHAIN_ALLOWED_ORIGINS", "")
    if raw.strip():
        return tuple(origin.strip() for origin in raw.split(",") if origin.strip())
    return ALLOWED_ORIGINS


def get_force_https() -> bool:
    raw = os.getenv("PROOFCHAIN_FORCE_HTTPS", "").strip().lower()
    if not raw:
        return is_production()
    return raw in {"1", "true", "yes"}


def get_trusted_proxy_hosts() -> tuple[str, ...]:
    raw = os.getenv("PROOFCHAIN_TRUSTED_PROXY_HOSTS", "").strip()
    return tuple(host.strip() for host in raw.split(",") if host.strip())


def get_allowed_hosts() -> tuple[str, ...]:
    """Host header allow-list for TrustedHostMiddleware.

    Defaults keep local development, container health checks and the test
    client working. Deployments should set the real hostnames explicitly.
    """
    raw = os.getenv(
        "PROOFCHAIN_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver"
    ).strip()
    return tuple(host.strip() for host in raw.split(",") if host.strip())


def get_enable_docs() -> bool:
    raw = os.getenv("PROOFCHAIN_ENABLE_DOCS", "").strip().lower()
    if not raw:
        return not is_production()
    return raw in {"1", "true", "yes"}


def get_cookie_secure() -> bool:
    raw = os.getenv("PROOFCHAIN_COOKIE_SECURE", "").strip().lower()
    if not raw:
        return is_production()
    return raw in {"1", "true", "yes"}


def get_cookie_samesite() -> str:
    value = os.getenv("PROOFCHAIN_COOKIE_SAMESITE", "lax").strip().lower()
    return value if value in {"lax", "strict", "none"} else "lax"


def get_rate_limit_enabled() -> bool:
    return os.getenv("PROOFCHAIN_RATE_LIMIT_ENABLED", "yes").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def get_rate_limit_window_seconds() -> int:
    return max(1, int(os.getenv("PROOFCHAIN_AUTH_RATE_LIMIT_WINDOW_SECONDS", "60")))


def get_rate_limit_login() -> int:
    return max(1, int(os.getenv("PROOFCHAIN_AUTH_RATE_LIMIT_LOGIN", "10")))


def get_rate_limit_register() -> int:
    return max(1, int(os.getenv("PROOFCHAIN_AUTH_RATE_LIMIT_REGISTER", "5")))


def get_rate_limit_refresh() -> int:
    return max(1, int(os.getenv("PROOFCHAIN_AUTH_RATE_LIMIT_REFRESH", "30")))


def get_rate_limit_password_change() -> int:
    return max(1, int(os.getenv("PROOFCHAIN_AUTH_RATE_LIMIT_PASSWORD_CHANGE", "5")))


def _positive_int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value


def get_session_absolute_hours(role: str) -> int:
    """Absolute refresh-session lifetime; 0 disables the cap."""
    default = 12 if role.casefold() in {"owner", "admin"} else 168
    return max(0, _positive_int_env("PROOFCHAIN_SESSION_ABSOLUTE_HOURS", default))


def get_session_idle_minutes(role: str) -> int:
    """Idle refresh-session lifetime; 0 disables the cap."""
    default = 120 if role.casefold() in {"owner", "admin"} else 480
    return max(0, _positive_int_env("PROOFCHAIN_SESSION_IDLE_MINUTES", default))


def get_malware_scanner() -> str:
    return os.getenv("PROOFCHAIN_MALWARE_SCANNER", "disabled").strip().lower()


def get_clamav_host() -> str:
    return os.getenv("PROOFCHAIN_CLAMAV_HOST", "127.0.0.1").strip()


def get_clamav_port() -> int:
    return int(os.getenv("PROOFCHAIN_CLAMAV_PORT", "3310"))


def get_ocr_engine() -> str:
    return os.getenv("OCR_ENGINE", "tesseract").strip().lower()


def get_ocr_timeout_seconds() -> int:
    return max(1, int(os.getenv("PROOFCHAIN_OCR_TIMEOUT", "30")))


def get_embedding_backend() -> str:
    return os.getenv("PROOFCHAIN_EMBEDDING_BACKEND", "auto").strip().lower()


def get_embedding_dimension() -> int:
    return int(os.getenv("PROOFCHAIN_EMBEDDING_DIM", "384"))


def get_ai_rate_limit_per_minute() -> int:
    return max(1, int(os.getenv("PROOFCHAIN_AI_RATE_LIMIT_PER_MINUTE", "20")))


def get_mcp_server_name() -> str:
    return os.getenv("MCP_SERVER_NAME", "proofchain-ai").strip() or "proofchain-ai"


def get_mcp_transport() -> str:
    value = os.getenv("MCP_TRANSPORT", "stdio").strip().lower()
    return value if value in {"stdio", "sse", "streamable-http", "http"} else "stdio"


def get_mcp_host() -> str:
    return os.getenv("MCP_HOST", "127.0.0.1").strip() or "127.0.0.1"


def get_mcp_port() -> int:
    return max(1, min(65535, int(os.getenv("MCP_PORT", "8001"))))


def get_mcp_auth_enabled() -> bool:
    if is_production():
        return True
    raw = os.getenv("MCP_AUTH_ENABLED", "true").strip().lower()
    return raw in {"1", "true", "yes"}


def get_mcp_request_timeout() -> float:
    return max(1.0, float(os.getenv("MCP_REQUEST_TIMEOUT", "30")))


def get_mcp_max_request_size() -> int:
    return max(1024, int(os.getenv("MCP_MAX_REQUEST_SIZE", "1048576")))


def get_mcp_log_level() -> str:
    level = os.getenv("MCP_LOG_LEVEL", "INFO").strip().upper()
    return level if level in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"} else "INFO"
