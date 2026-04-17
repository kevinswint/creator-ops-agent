"""MCP client that connects to the Roblox OpenCloud MCP server via stdio."""

from __future__ import annotations

import asyncio
import json
import os
import time
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from typing import Any

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from .errors import (
    ErrorClass,
    MCPToolError,
    MAX_RETRIES,
    classify_error,
    get_backoff_seconds,
)
from .logger import StructuredLogger
from .rate_limiter import TokenBucket
from .types import ToolResult


class MCPClient:
    """manages stdio connection to the Roblox OpenCloud MCP server."""

    def __init__(
        self,
        server_script_path: str,
        api_key: str,
        rate_limiter: TokenBucket,
        logger: StructuredLogger,
    ):
        self._server_script_path = server_script_path
        self._api_key = api_key
        self._rate_limiter = rate_limiter
        self._logger = logger
        self._session: ClientSession | None = None
        self._exit_stack: AsyncExitStack | None = None
        self._available_tools: set[str] = set()

    async def connect(self) -> None:
        """spawn the MCP server and initialize the session."""
        env = {**os.environ, "ROBLOX_API_KEY": self._api_key}
        server_params = StdioServerParameters(
            command="node",
            args=[self._server_script_path],
            env=env,
        )

        self._exit_stack = AsyncExitStack()
        read_stream, write_stream = await self._exit_stack.enter_async_context(
            stdio_client(server_params)
        )
        self._session = await self._exit_stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )
        await self._session.initialize()

        # discover available tools
        tools_result = await self._session.list_tools()
        self._available_tools = {t.name for t in tools_result.tools}
        self._logger.log_event(
            "mcp_connected",
            {"tools_available": len(self._available_tools)},
        )

    def has_tool(self, name: str) -> bool:
        """check if a tool exists on the server."""
        return name in self._available_tools

    @property
    def available_tools(self) -> set[str]:
        return set(self._available_tools)

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> ToolResult:
        """call an MCP tool with rate limiting, error classification, and retries."""
        if not self._session:
            raise RuntimeError("not connected — call connect() first")

        retry_count = 0
        last_error: str | None = None

        while True:
            wait_time = await self._rate_limiter.acquire()
            if wait_time > 0.5:
                self._logger.log_warning(
                    f"rate limiter waited {wait_time:.1f}s",
                    {"tool": tool_name},
                )

            start = time.monotonic()
            timestamp = datetime.now(timezone.utc).isoformat()

            try:
                result = await self._session.call_tool(tool_name, arguments)
                elapsed_ms = (time.monotonic() - start) * 1000

                # extract text from content blocks
                raw_text = ""
                for block in result.content:
                    if hasattr(block, "text"):
                        raw_text += block.text

                # check for error in response
                is_error = raw_text.startswith("Error:")
                error_message = raw_text if is_error else None

                if is_error:
                    error_class = classify_error(raw_text)
                    if error_class == ErrorClass.RETRYABLE and retry_count < MAX_RETRIES:
                        retry_count += 1
                        backoff = get_backoff_seconds(retry_count)
                        self._logger.log_warning(
                            f"retrying {tool_name} ({retry_count}/{MAX_RETRIES}) after {backoff:.1f}s: {raw_text[:100]}",
                        )
                        await asyncio.sleep(backoff)
                        continue

                # parse JSON if possible
                parsed = None
                if not is_error:
                    try:
                        parsed = json.loads(raw_text)
                    except (json.JSONDecodeError, ValueError):
                        pass

                tool_result = ToolResult(
                    tool_name=tool_name,
                    arguments=arguments,
                    raw_text=raw_text,
                    parsed_json=parsed,
                    is_error=is_error,
                    error_message=error_message,
                    duration_ms=elapsed_ms,
                    timestamp=timestamp,
                    retry_count=retry_count,
                )
                self._logger.log_tool_call(tool_result)
                return tool_result

            except Exception as exc:
                elapsed_ms = (time.monotonic() - start) * 1000
                error_msg = str(exc)

                if retry_count < MAX_RETRIES:
                    retry_count += 1
                    backoff = get_backoff_seconds(retry_count)
                    self._logger.log_warning(
                        f"exception calling {tool_name}, retrying ({retry_count}/{MAX_RETRIES}): {error_msg[:100]}",
                    )
                    await asyncio.sleep(backoff)
                    continue

                tool_result = ToolResult(
                    tool_name=tool_name,
                    arguments=arguments,
                    raw_text="",
                    parsed_json=None,
                    is_error=True,
                    error_message=error_msg,
                    duration_ms=elapsed_ms,
                    timestamp=timestamp,
                    retry_count=retry_count,
                )
                self._logger.log_tool_call(tool_result)
                return tool_result

    async def call_tool_json(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """call a tool with response_format=json and parse the result."""
        args = {**arguments, "response_format": "json"}
        result = await self.call_tool(tool_name, args)
        if result.is_error:
            raise MCPToolError(tool_name, result.error_message or "unknown error", False)
        if result.parsed_json is not None:
            return result.parsed_json
        # fallback: try parsing raw text
        try:
            return json.loads(result.raw_text)
        except (json.JSONDecodeError, ValueError):
            return {"raw": result.raw_text}

    async def disconnect(self) -> None:
        """close the session and terminate the server process."""
        if self._exit_stack:
            await self._exit_stack.aclose()
            self._exit_stack = None
        self._session = None
        self._available_tools.clear()
        self._logger.log_event("mcp_disconnected")
