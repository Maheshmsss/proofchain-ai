"""Phase 6.1 & 6.11 — Dedicated FastMCP server entrypoint and HTTP/stdio lifecycle."""

import argparse
from contextlib import asynccontextmanager
import logging
from pathlib import Path
import sys

_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from backend.app.core.config import (
    get_allowed_origins,
    get_mcp_auth_enabled,
    get_mcp_host,
    get_mcp_max_request_size,
    get_mcp_port,
    get_mcp_server_name,
    get_mcp_transport,
    is_production,
)
from backend.app.mcp.auth import ProofChainSecurityMiddleware, ProofChainTokenVerifier
from backend.app.mcp.prompts import register_mcp_prompts
from backend.app.mcp.resources import register_mcp_resources
from backend.app.mcp.tools_ai import register_ai_tools
from backend.app.mcp.tools_database import register_database_tools
from backend.app.mcp.tools_documents import register_document_tools
from backend.app.mcp.tools_rag import register_rag_tools

logger = logging.getLogger("proofchain.mcp.server")


@asynccontextmanager
async def _mcp_lifespan(server: FastMCP):
    logger.info("Starting ProofChain AI MCP server (%s)", get_mcp_server_name())
    try:
        yield {"server_name": get_mcp_server_name()}
    finally:
        logger.info("Shutting down ProofChain AI MCP server cleanly")


def create_mcp_server(*, enable_http_auth: bool | None = None) -> FastMCP:
    """Create and register all Phase 6 tools, resources, prompts, security & routes."""
    use_auth = get_mcp_auth_enabled() if enable_http_auth is None else bool(enable_http_auth)
    if is_production() and not use_auth:
        raise RuntimeError("MCP authentication cannot be disabled in production.")

    mcp = FastMCP(
        name=get_mcp_server_name(),
        instructions=(
            "ProofChain AI Model Context Protocol server. All tools, resources, and prompts "
            "are strictly authenticated, RBAC-governed, and isolated by the caller's verified organization."
        ),
        version="1.0.0",
        auth=ProofChainTokenVerifier() if use_auth else None,
        middleware=[ProofChainSecurityMiddleware()],
        lifespan=_mcp_lifespan,
        mask_error_details=True,
        strict_input_validation=True,
    )

    register_database_tools(mcp)
    register_document_tools(mcp)
    register_rag_tools(mcp)
    register_ai_tools(mcp)
    register_mcp_resources(mcp)
    register_mcp_prompts(mcp)

    @mcp.custom_route("/health", methods=["GET"])
    async def health_check(request: Request) -> JSONResponse:
        # Unauthenticated liveness only: do not disclose the server name or
        # authentication configuration.
        return JSONResponse(
            {
                "status": "ok",
                "service": "proofchain-mcp",
            }
        )

    return mcp


def create_http_app(
    mcp: FastMCP | None = None,
    *,
    transport: str = "streamable-http",
    path: str | None = None,
):
    server = mcp or create_mcp_server()
    return server.http_app(
        path=path,
        transport=transport,  # type: ignore[arg-type]
        allowed_origins=list(get_allowed_origins()),
        max_request_body_size=get_mcp_max_request_size(),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ProofChain AI FastMCP Server")
    parser.add_argument(
        "--transport",
        default=get_mcp_transport(),
        choices=["stdio", "http", "streamable-http", "sse"],
    )
    parser.add_argument("--host", default=get_mcp_host())
    parser.add_argument("--port", type=int, default=get_mcp_port())
    args = parser.parse_args()

    server = create_mcp_server()
    if args.transport == "stdio":
        server.run(transport="stdio")
    else:
        server.run(transport=args.transport, host=args.host, port=args.port)


mcp = create_mcp_server()


if __name__ == "__main__":
    main()
