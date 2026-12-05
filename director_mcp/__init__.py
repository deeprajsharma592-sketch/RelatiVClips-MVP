"""Phase 14-15 MCP server package exposing ``director_tools`` over stdio JSON-RPC."""

from __future__ import annotations

from director_mcp.server import (
    DEFAULT_PROTOCOL_VERSION,
    SERVER_NAME,
    SERVER_VERSION,
    DirectorMCPServer,
    call_tool,
    handle_jsonrpc_request,
    list_tools,
    main,
    serve_stdio,
)

__all__ = [
    "DEFAULT_PROTOCOL_VERSION",
    "DirectorMCPServer",
    "SERVER_NAME",
    "SERVER_VERSION",
    "call_tool",
    "handle_jsonrpc_request",
    "list_tools",
    "main",
    "serve_stdio",
]
