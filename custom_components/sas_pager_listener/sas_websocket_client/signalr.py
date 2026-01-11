"""Bare-bones SignalR websocket listener using asyncio + websockets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable, Optional
import asyncio
import json
import logging
import random
import ssl

import websockets
from websockets.client import WebSocketClientProtocol

from .models import SASConfig, TokenSet
from .auth import SASAuthenticator, SignalrAuthenticator

logger = logging.getLogger(__name__)

AsyncFrameHandler = Callable[[dict], Awaitable[None]]
AsyncMessageHandler = Callable[[dict], Awaitable[None]]


@dataclass
class FrameHandlers:
    """Optional async callbacks for specific SignalR frame types."""
    invocation: Optional[AsyncFrameHandler] = None   # type == 1
    completion: Optional[AsyncFrameHandler] = None   # type == 3
    ping: Optional[AsyncFrameHandler] = None         # type == 6
    close: Optional[AsyncFrameHandler] = None        # type == 7
    unknown: Optional[AsyncFrameHandler] = None      # anything else


class AsyncSignalRListener:
    """
    Minimal SignalR websocket listener (async).

    - connect(): auth + negotiate + websocket connect + SignalR handshake
    - run(): receive loop
    - stop(): closes websocket / cancels loop

    Keeps:
    - record separator splitting (0x1e)
    - frame dispatch by type
    - pager message extraction from invocation frames
    """

    RECORD_SEPARATOR = "\x1e"

    FRAME_PING = {"type": 6}
    FRAME_HANDSHAKE = {"protocol": "json", "version": 1}

    def __init__(
        self,
        config: SASConfig,
        *,
        on_message: Optional[AsyncMessageHandler] = None,
        frame_handlers: Optional[FrameHandlers] = None,
        logger_: Optional[logging.Logger] = None,
    ):
        self.config = config
        self.log = logger_ or logger

        self.authenticator = SASAuthenticator(config)
        self.token_set: Optional[TokenSet] = None

        # Empty message handler by default
        self.on_message_cb: AsyncMessageHandler = on_message or (lambda _msg: asyncio.sleep(0))

        self.handlers = frame_handlers or FrameHandlers()

        self._ws: Optional[WebSocketClientProtocol] = None
        self._stop_event = asyncio.Event()
        self._task: Optional[asyncio.Task[None]] = None
        self._ping_task: Optional[asyncio.Task[None]] = None

    # ---------- lifecycle ----------

    async def start(self) -> None:
        """Start listening as an asyncio Task."""
        if self._task and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self.run(), name="AsyncSignalRListener")

    async def stop(self) -> None:
        """Stop listening and close websocket."""
        self._stop_event.set()
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass

        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

        if self._ping_task:
            self._ping_task.cancel()
            try:
                await self._ping_task
            except asyncio.CancelledError:
                pass

    async def run(self) -> None:
        """
        Main loop: connect -> recv loop -> reconnect on network-ish failures.
        """
        backoff = 1.0

        while not self._stop_event.is_set():
            try:
                self.log.info("Attempting to reconnect to SignalR...")
                await self._connect()

                # start ping task AFTER connect/handshake
                self._start_ping_task(interval=15.0)

                # Reset backoff on successful connection
                backoff = 1.0
                
                # Log successful connection
                self.log.info("SignalR connection established successfully")

                # blocks until connection closes or stop requested
                await self._recv_loop()

                # If recv_loop returns without exception, treat as normal close.
                if not self._stop_event.is_set():
                    self.log.warning("WebSocket closed; reconnecting")

            except (websockets.exceptions.ConnectionClosed, websockets.exceptions.ConnectionClosedError, OSError, asyncio.TimeoutError, ConnectionError) as e:
                if self._stop_event.is_set():
                    return
                self.log.warning("Connection lost (%s): %s", type(e).__name__, e)

            except asyncio.CancelledError:
                # normal shutdown
                raise

            except Exception as e:
                # unexpected bugs: log and still attempt reconnect (your choice)
                if self._stop_event.is_set():
                    return
                self.log.exception("Unexpected error in listener loop: %s", e)

            finally:
                await self._cleanup()

            # Reconnect delay with exponential backoff + small jitter
            if self._stop_event.is_set():
                return

            jitter = random.uniform(0, 0.3)
            sleep_for = min(max_backoff, backoff) + jitter
            self.log.info("Reconnecting in %.1f seconds (backoff: %.1f)", sleep_for, backoff)
            await asyncio.sleep(sleep_for)
            backoff = min(max_backoff, backoff * 2)

        # exit when stop is set

    async def send(self, obj: dict) -> None:
        if self._ws is None or self._ws.closed:
            raise websockets.exceptions.ConnectionClosed(None, None)
        await self._ws.send(json.dumps(obj) + self.RECORD_SEPARATOR)

    async def handshake(self) -> None:
        await self.send(self.FRAME_HANDSHAKE)
        _ = await self._ws.recv()          # handshake response
        await self.send(self.FRAME_PING)  # optional keepalive/ping

    def _start_ping_task(self, interval: float = 15.0) -> None:
        if self._ping_task and not self._ping_task.done():
            return
        self._ping_task = asyncio.create_task(self._ping_loop(interval))

    async def _ping_loop(self, interval: float = 15.0) -> None:
        try:
            while not self._stop_event.is_set():
                await asyncio.sleep(interval)
                if self._ws is None or self._ws.closed:
                    return
                try:
                    await self.send(self.FRAME_PING)
                except (websockets.exceptions.ConnectionClosed, OSError, asyncio.TimeoutError):
                    # Ping failed, connection is likely dead
                    self.log.debug("Ping failed, connection appears to be lost")
                    return
        except asyncio.CancelledError:
            pass

    # ---------- connect / cleanup ----------

    async def _connect(self) -> None:
        # 1) Auth (blocking) -> run in a worker thread
        self.token_set = await asyncio.to_thread(self.authenticator.authenticate)

        # 2) Negotiate SignalR websocket URL (blocking) -> worker thread
        def negotiate() -> str:
            signalr_auth = SignalrAuthenticator(self.authenticator, self.config, self.token_set)
            conn_info = signalr_auth.authenticate()
            return conn_info.get_url()

        ws_url = await asyncio.to_thread(negotiate)

        # 3) Create SSL context in thread pool to avoid blocking calls
        def create_ssl_context() -> ssl.SSLContext:
            context = ssl.create_default_context()
            return context

        ssl_context = await asyncio.to_thread(create_ssl_context)

        # 4) Connect websocket (async) with pre-created SSL context
        self._ws = await websockets.connect(ws_url, ssl=ssl_context)

        # 5) SignalR handshake
        await self.handshake()

    async def _cleanup(self) -> None:
        """Clean up websocket connection and ping task."""
        if self._ping_task and not self._ping_task.done():
            self._ping_task.cancel()
            try:
                await self._ping_task
            except asyncio.CancelledError:
                pass
            self._ping_task = None

        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None

    # ---------- receive + dispatch ----------

    async def _recv_loop(self) -> None:
        assert self._ws is not None

        while not self._stop_event.is_set():
            try:
                raw = await asyncio.wait_for(self._ws.recv(), timeout=60)  # str | bytes
                if raw is None:
                    return

                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", errors="replace")

                await self._handle_raw(raw)
            except asyncio.TimeoutError:
                # Timeout waiting for message - this is expected during network issues
                self.log.debug("Timeout waiting for WebSocket message, checking connection...")
                # Let the outer exception handler deal with reconnection
                raise

    async def _handle_raw(self, raw_message: str) -> None:
        for segment in raw_message.split(self.RECORD_SEPARATOR):
            if not segment or segment.isspace():
                continue
            try:
                await self._process_frame(segment)
            except json.JSONDecodeError:
                # minimal: ignore junk segments
                continue

    async def _process_frame(self, frame_json: str) -> None:
        frame = json.loads(frame_json)
        if not isinstance(frame, dict):
            return

        frame_type = frame.get("type")
        if frame_type is None:
            return

        if frame_type == 1:  # invocation
            if self.handlers.invocation:
                await self.handlers.invocation(frame)
                return

            for msg in self._extract_pager_messages(frame):
                await self.on_message(msg)

        elif frame_type == 3:  # completion
            if self.handlers.completion:
                await self.handlers.completion(frame)
            await self.stop()

        elif frame_type == 6:  # ping
            if self.handlers.ping:
                await self.handlers.ping(frame)
            # otherwise ignore

        elif frame_type == 7:  # close
            if self.handlers.close:
                await self.handlers.close(frame)
            await self.stop()

        else:
            if self.handlers.unknown:
                await self.handlers.unknown(frame)

    def _extract_pager_messages(self, frame: dict) -> list[dict]:
        args = frame.get("arguments")
        if not isinstance(args, list) or len(args) < 3:
            return []
        messages = args[2]
        if not isinstance(messages, list):
            return []
        return [m for m in messages if isinstance(m, dict)]

    # ---------- handler ----------

    async def on_message(self, message: dict) -> None:
        """Empty message handler (override in subclass or pass callback)."""
        await self.on_message_cb(message)
