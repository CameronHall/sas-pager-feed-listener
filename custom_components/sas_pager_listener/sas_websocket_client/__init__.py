"""
SAS WebSocket Listener

A Python library for connecting to CFA's Supplementary Alerting Service (SAS)
via OIDC authentication and SignalR WebSocket to receive pager messages.
"""

__version__ = "0.1.0"

from .models import SASConfig, TokenSet, ConnectionInfo
from .signalr import AsyncSignalRListener
from .parsing import (
    ParsedData,
    MessageParser,
    CFAMessageParser,
    MessageEnhancer,
)

__all__ = [
    "__version__",
    "SASConfig",
    "TokenSet",
    "ConnectionInfo",
    "AsyncSignalRListener",
    "ParsedData",
    "MessageParser",
    "CFAMessageParser",
    "MessageEnhancer",
]
