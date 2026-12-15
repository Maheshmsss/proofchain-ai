"""Phase 6.8 — Dynamic MCP Client adapter for LangGraph & LangChain StructuredTools."""

import asyncio
from datetime import timedelta
import json
import logging
import time
from typing import Any

from fastmcp import Client, FastMCP
from langchain_core.tools import StructuredTool
from pydantic import Field, create_model

from backend.app.core.config import get_mcp_request_timeout
from backend.app.mcp.audit import scrub_sensitive_text
from backend.app.mcp.auth import mcp_auth_context

logger = logging.getLogger("proofchain.agents.mcp_client")

_JSON_TYPE_MAP: dict[str, type] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "array": list,
    "object": dict,
}


def _resolve_json_type(prop_schema: dict[str, Any]) -> type:
    if "type" in prop_schema and isinstance(prop_schema["type"], str):
        return _JSON_TYPE_MAP.get(prop_schema["type"], Any)
    any_of = prop_schema.get("anyOf")
    if isinstance(any_of, list):
        non_null = [item for item in any_of if isinstance(item, dict) and item.get("type") != "null"]
        if non_null and isinstance(non_null[0].get("type"), str):
            return _JSON_TYPE_MAP.get(non_null[0]["type"], Any)
    return Any


def _schema_to_pydantic(tool_name: str, input_schema: dict[str, Any]):
    properties = input_schema.get("properties") or {}
    required = set(input_schema.get("required") or [])
    fields: dict[str, Any] = {}
    for prop_name, prop_meta in properties.items():
        if not isinstance(prop_meta, dict):
            continue
        py_type = _resolve_json_type(prop_meta)
        desc = prop_meta.get("description") or prop_name
        if prop_name in required:
            fields[prop_name] = (py_type, Field(description=desc))
        else:
            default_val = prop_meta.get("default")
            fields[prop_name] = (py_type | None, Field(default=default_val, description=desc))
    return create_model(f"{tool_name}_Args", **fields)


def _extract_tool_payload(call_result: Any) -> Any:
    structured = getattr(call_result, "structured_content", None)
    if structured is not None:
        return structured
    data = getattr(call_result, "data", None)
    if data is not None:
        return data
    content = getattr(call_result, "content", None) or []
    texts = [getattr(item, "text", None) for item in content if getattr(item, "text", None)]
    if not texts:
        return {}
    joined = "\n".join(texts)
    try:
        return json.loads(joined)
    except ValueError:
        return {"text": joined}


def _is_transient_transport_error(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, ConnectionError, OSError)):
        return True
    msg = str(exc).lower()
    return "timed out" in msg or "connection reset" in msg or "temporarily unavailable" in msg


class ProofChainMCPClient:
    """Authenticated MCP client wrapping FastMCP with timeouts, retries & dedup."""

    def __init__(
        self,
        *,
        target: FastMCP | str,
        auth_token: str | None,
        timeout_seconds: float | None = None,
        max_retries: int = 1,
        verify: Any = None,
    ) -> None:
        self.target = target
        self.auth_token = auth_token
        self.verify = verify
        self.timeout_seconds = (
            float(timeout_seconds) if timeout_seconds is not None else get_mcp_request_timeout()
        )
        self.max_retries = max(0, min(3, int(max_retries)))

    def _build_client(self) -> Client:
        auth_arg = self.auth_token if isinstance(self.target, str) and self.auth_token else None
        return Client(
            self.target,
            timeout=timedelta(seconds=self.timeout_seconds),
            init_timeout=timedelta(seconds=self.timeout_seconds),
            auth=auth_arg,
            verify=self.verify,
        )

    async def discover_tools(self) -> list[dict[str, Any]]:
        if not self.auth_token:
            raise PermissionError("Bearer token is required to discover MCP tools.")
        with mcp_auth_context(self.auth_token):
            async with self._build_client() as client:
                tools = await client.list_tools()
                return [
                    {
                        "name": t.name,
                        "description": t.description or "",
                        "input_schema": dict(getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {}),
                    }
                    for t in tools
                ]

    async def invoke_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> Any:
        if not self.auth_token:
            raise PermissionError("Bearer token is required to invoke MCP tools.")
        clean_args = {k: v for k, v in (arguments or {}).items() if v is not None}
        last_exc: Exception | None = None

        for attempt in range(self.max_retries + 1):
            started = time.perf_counter()
            try:
                with mcp_auth_context(self.auth_token):
                    async with self._build_client() as client:
                        result = await asyncio.wait_for(
                            client.call_tool(tool_name, clean_args, raise_on_error=True),
                            timeout=self.timeout_seconds,
                        )
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                logger.info(
                    "mcp_client_call tool=%s status=ok attempt=%d duration_ms=%.2f",
                    tool_name,
                    attempt + 1,
                    elapsed_ms,
                )
                return _extract_tool_payload(result)
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                last_exc = exc
                transient = _is_transient_transport_error(exc)
                logger.warning(
                    "mcp_client_call tool=%s status=error attempt=%d transient=%s duration_ms=%.2f error=%s",
                    tool_name,
                    attempt + 1,
                    transient,
                    elapsed_ms,
                    scrub_sensitive_text(type(exc).__name__),
                )
                if transient and attempt < self.max_retries:
                    await asyncio.sleep(0.1 * (attempt + 1))
                    continue
                raise

        assert last_exc is not None
        raise last_exc

    async def to_langchain_tools(self) -> list[StructuredTool]:
        """Convert dynamically discovered MCP tools into LangGraph-ready StructuredTools."""
        specs = await self.discover_tools()
        lc_tools: list[StructuredTool] = []
        for spec in specs:
            tool_name = spec["name"]
            args_model = _schema_to_pydantic(tool_name, spec["input_schema"])

            async def _invoke(_name: str = tool_name, **kwargs: Any) -> str:
                res = await self.invoke_tool(_name, kwargs)
                return json.dumps(res, default=str)

            def _sync_stub(_name: str = tool_name, **kwargs: Any) -> str:
                return asyncio.run(_invoke(_name=_name, **kwargs))

            lc_tools.append(
                StructuredTool.from_function(
                    func=_sync_stub,
                    coroutine=_invoke,
                    name=tool_name,
                    description=spec["description"],
                    args_schema=args_model,
                )
            )
        return lc_tools
