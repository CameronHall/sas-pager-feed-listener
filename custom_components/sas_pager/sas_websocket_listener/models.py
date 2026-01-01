"""Data models for SAS WebSocket Listener."""

from dataclasses import dataclass
from typing import Optional
import time
import base64
import json

@dataclass
class SASConfig:
    """Configuration for SAS authentication and connection."""
    
    username: str
    password: str
    client_id: str = "js_oidc"
    redirect_uri: str = "https://sas.em.vic.gov.au/signin-callback.html"
    scope: str = "openid profile APISAS APISAS2 offline_access"
    identity_base_url: str = "https://identity.sas.em.vic.gov.au"
    challenge_url: str = ""  # Full challenge URL with provider and returnUrl
    provider: str = ""  # External auth provider (e.g., "CFA-ADFS-Prod" for CFA AD login)
    signalr_base_url: str = "https://sas.em.vic.gov.au"  # Base URL for SAS SignalR service
    hub_name: str = "emvsashub"  # SignalR hub name
    signalr_negotiate_url: str = "https://signalr-evmsas-prd-aue-001.service.signalr.net/client/negotiate"  # Override negotiate endpoint if needed

    # Convenience computed properties
    @property
    def authorize_url(self):
        return f"{self.identity_base_url}/connect/authorize"

    @property
    def token_url(self):
        return f"{self.identity_base_url}/connect/token"

    @property
    def device_cookie_url(self):
        return f"{self.identity_base_url}/SASUserProfileUnAuthorized/DeviceCookie"



@dataclass
class TokenSet:
    """OAuth tokens with expiry tracking."""
    
    refresh_token: str
    access_token: Optional[str] = None
    id_token: Optional[str] = None
    expires_at: float = 0.0  # Unix timestamp
    
    def needs_refresh(self, buffer_seconds: int = 300) -> bool:
        """
        Check if token needs refresh (with configurable buffer).
        
        Args:
            buffer_seconds: Number of seconds before expiry to consider token as needing refresh.
                          Default is 300 seconds (5 minutes).
        
        Returns:
            True if current time is within buffer_seconds of expiry, False otherwise.
        """
        current_time = time.time()
        return current_time >= (self.expires_at - buffer_seconds)

    def get_user_id(self) -> str:
        parts = self.id_token.split(".")
        if len(parts) != 3:
            raise Exception("Invalid id token")

        payload_part = parts[1]

        # Fix missing padding
        padding = '=' * (-len(payload_part) % 4)
        payload_part += padding

        decoded_bytes = base64.urlsafe_b64decode(payload_part)
        payload = json.loads(decoded_bytes.decode("utf-8"))

        return payload["sub"]
            

@dataclass
class ConnectionInfo:
    """SignalR connection information from negotiation."""
    
    url: str  # WebSocket URL
    access_token: str  # SignalR access token
    connection_id: str  # Connection identifier
    hub_name: str # SignalR Hub Name

    def get_url(self) -> str:
        return f"{self.url}?hub={self.hub_name}&id={self.connection_id}&access_token={self.access_token}"