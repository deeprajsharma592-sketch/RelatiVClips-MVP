"""MCP stdio server exposing ``director_tools`` without modifying tool implementations.

Provides both direct Python helpers (:func:`list_tools`, :func:`call_tool`) and
a JSON-RPC 2.0 stdio handler (:class:`DirectorMCPServer`, :func:`serve_stdio`)
compatible with MCP ``initialize``, ``ping``, ``tools/list``, and ``tools/call``.
"""

from __future__ import annotations

import copy
import json
import sys
from typing import Any, Mapping, Optional, Sequence, TextIO

from director_tools import TOOL_SPECS, dispatch_tool

SERVER_NAME = "relativ-director-mcp"
SERVER_VERSION = "0.1.0"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"

JSONRPC_PARSE_ERROR = -32700
JSONRPC_INVALID_REQUEST = -32600
JSONRPC_METHOD_NOT_FOUND = -32601
JSONRPC_INVALID_PARAMS = -32602
JSONRPC_INTERNAL_ERROR = -32603


def list_tools() -> list[dict[str, Any]]:
    """Return every ``director_tools`` entry in MCP tool-definition format."""
    return [
        {
            "name": spec["name"],
            "description": spec["description"],
            "inputSchema": copy.deepcopy(spec["parameters"]),
        }
        for spec in TOOL_SPECS
    ]


def call_tool(
    name: str,
    arguments: Mapping[str, Any] | str | None = None,
) -> dict[str, Any]:
    """Invoke one ``director_tools`` tool by name via ``dispatch_tool``."""
    return dispatch_tool(name, arguments)


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(
    req_id: Any,
    code: int,
    message: str,
    data: Any = None,
) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class DirectorMCPServer:
    """JSON-RPC 2.0 MCP server wrapping :mod:`director_tools`."""

    def __init__(
        self,
        *,
        name: str = SERVER_NAME,
        version: str = SERVER_VERSION,
        protocol_version: str = DEFAULT_PROTOCOL_VERSION,
    ) -> None:
        self.name = name
        self.version = version
        self.protocol_version = protocol_version
        self.initialized = False

    def list_tools(self) -> list[dict[str, Any]]:
        return list_tools()

    def call_tool(
        self,
        name: str,
        arguments: Mapping[str, Any] | str | None = None,
    ) -> dict[str, Any]:
        return call_tool(name, arguments)

    def handle_request(self, request: Any) -> Optional[dict[str, Any]]:
        """Process one decoded JSON-RPC 2.0 request object.

        Returns ``None`` for notifications (messages without an ``"id"`` field).
        """
        if not isinstance(request, Mapping):
            return _jsonrpc_error(None, JSONRPC_INVALID_REQUEST, "Request must be a JSON object")

        has_id = "id" in request
        req_id = request.get("id")
        if request.get("jsonrpc") != "2.0":
            return _jsonrpc_error(req_id, JSONRPC_INVALID_REQUEST, "jsonrpc must be '2.0'")

        method = request.get("method")
        if not isinstance(method, str) or not method.strip():
            return _jsonrpc_error(req_id, JSONRPC_INVALID_REQUEST, "method must be a non-empty string")

        params = request.get("params")
        if params is None:
            params = {}
        elif not isinstance(params, Mapping):
            if not has_id:
                return None
            return _jsonrpc_error(req_id, JSONRPC_INVALID_PARAMS, "params must be a JSON object")

        # Notifications do not receive a JSON-RPC response.
        if not has_id:
            if method == "notifications/initialized":
                self.initialized = True
            return None

        if method == "initialize":
            client_version = params.get("protocolVersion")
            negotiated_version = (
                client_version
                if isinstance(client_version, str) and client_version.strip()
                else self.protocol_version
            )
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": negotiated_version,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": self.name, "version": self.version},
                },
            )

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": self.list_tools()})

        if method == "tools/call":
            tool_name = params.get("name")
            if not isinstance(tool_name, str) or not tool_name.strip():
                return _jsonrpc_error(
                    req_id,
                    JSONRPC_INVALID_PARAMS,
                    "tools/call requires a non-empty string 'name'",
                )
            arguments = params.get("arguments")
            if arguments is not None and not isinstance(arguments, (Mapping, str)):
                return _jsonrpc_error(
                    req_id,
                    JSONRPC_INVALID_PARAMS,
                    "tools/call 'arguments' must be an object or JSON string",
                )
            result = self.call_tool(tool_name, arguments)
            is_error = not bool(result.get("ok", True))
            return _jsonrpc_result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(result, ensure_ascii=False),
                        }
                    ],
                    "structuredContent": result,
                    "isError": is_error,
                },
            )

        return _jsonrpc_error(req_id, JSONRPC_METHOD_NOT_FOUND, f"Method not found: {method}")

    def handle_line(self, line: str) -> Optional[str]:
        """Parse one newline-delimited JSON-RPC message and return serialized reply."""
        stripped = line.strip()
        if not stripped:
            return None
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as error:
            return json.dumps(
                _jsonrpc_error(None, JSONRPC_PARSE_ERROR, f"Parse error: {error}"),
                ensure_ascii=False,
            )
        response = self.handle_request(payload)
        if response is None:
            return None
        return json.dumps(response, ensure_ascii=False)

    def serve_stdio(
        self,
        stdin: Optional[TextIO] = None,
        stdout: Optional[TextIO] = None,
    ) -> int:
        """Run the newline-delimited JSON-RPC stdio loop until EOF."""
        in_stream = stdin if stdin is not None else sys.stdin
        out_stream = stdout if stdout is not None else sys.stdout
        for raw_line in in_stream:
            reply = self.handle_line(raw_line)
            if reply is not None:
                out_stream.write(reply + "\n")
                out_stream.flush()
        return 0


def handle_jsonrpc_request(
    request: Any,
    server: Optional[DirectorMCPServer] = None,
) -> Optional[dict[str, Any]]:
    """Handle a single JSON-RPC 2.0 request dict using ``DirectorMCPServer``."""
    srv = server if server is not None else DirectorMCPServer()
    return srv.handle_request(request)


def serve_stdio(
    stdin: Optional[TextIO] = None,
    stdout: Optional[TextIO] = None,
    server: Optional[DirectorMCPServer] = None,
) -> int:
    """Serve ``director_tools`` over stdio JSON-RPC."""
    srv = server if server is not None else DirectorMCPServer()
    return srv.serve_stdio(stdin=stdin, stdout=stdout)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint for ``python -m director_mcp.server``."""
    _ = argv
    return serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
