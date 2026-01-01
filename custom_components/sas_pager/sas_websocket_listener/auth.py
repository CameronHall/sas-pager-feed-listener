import base64
import hashlib
import secrets
import re
import urllib.parse
import time
from dataclasses import dataclass
from typing import Optional, Dict
from .models import SASConfig, TokenSet, ConnectionInfo
import requests

# ------------------------------------------------------------
# INTERNAL HELPER FUNCTIONS
# ------------------------------------------------------------

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/143.0.0.0 Safari/537.36"
)

# Extracted from HAR
X_ATT_DEVICE_ID = (
    "platform=MacIntel|deviceName=null|browserVersion=Chrome|modelName=null|"
    "version=5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36|"
    "deviceId=MacIntelGoogleInc.Chrome|browserVendor=Google Inc.|"
    "oscpu=null|manufacturer=null|serial=null"
)


def _generate_pkce():
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode()
    hashed = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(hashed).rstrip(b"=").decode()
    return verifier, challenge


def _extract_verification_token(html):
    m = re.search(
        r'name="__RequestVerificationToken"[^>]*value="([^"]+)"',
        html,
        flags=re.IGNORECASE,
    )
    if not m:
        raise RuntimeError("Unable to find __RequestVerificationToken in login page")
    return m.group(1)


def _extract_return_url(login_url):
    parsed = urllib.parse.urlparse(login_url)
    qs = urllib.parse.parse_qs(parsed.query)
    return qs.get("ReturnUrl", qs.get("returnUrl", [""]))[0]


def _register_device(session: requests.Session, config: SASConfig, referer: str):
    headers = {
        "User-Agent": BROWSER_UA,
        "Accept": "*/*",
        "Accept-Encoding": "gzip, deflate, br, zstd",
        "Accept-Language": "en-US,en;q=0.7",
        "X-Requested-With": "XMLHttpRequest",
        "X-ATT-DeviceId": X_ATT_DEVICE_ID,
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
        "Sec-GPC": "1",
        "sec-ch-ua": '"Brave";v="143", "Chromium";v="143", "Not A(Brand";v="24"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"macOS"',
        "Referer": referer,
    }

    resp = session.get(config.device_cookie_url, headers=headers)

    if resp.status_code >= 400:
        raise RuntimeError(
            f"DeviceCookie failed ({resp.status_code}): {resp.text}"
        )

class SASAuthenticator:

    def __init__(self, config: SASConfig):
        self.config = config
        self.session = requests.Session()
         # PKCE + state
        self.code_verifier, code_challenge = _generate_pkce()
        state = secrets.token_hex(16)

        # STEP 1 — GET /connect/authorize
        self.params = {
            "client_id": config.client_id,
            "redirect_uri": config.redirect_uri,
            "response_type": "code",
            "scope": config.scope,
            "response_mode": "query",
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "prompt": "login",
            "enableLocalLogin": "true",
            "darkTheme": "true",
            "state": state,
        }



    """
    Uses a SASConfig object to perform the full SAS login flow
    and returns the token response (dict).
    """
    def authenticate(self) -> TokenSet:
        self.session.headers.update({
            "User-Agent": BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br, zstd",
        })

       
        auth_resp = self.session.get(self.config.authorize_url, params=self.params)
        auth_resp.raise_for_status()

        login_page_html = auth_resp.text
        login_url = auth_resp.url

        verification_token = _extract_verification_token(login_page_html)
        return_url = _extract_return_url(login_url)

        # STEP 2 — DeviceCookie
        _register_device(self.session, self.config, login_url)

        # STEP 3 — POST credentials
        form = {
            "ReturnUrl": return_url,
            "Username": self.config.username,
            "Password": self.config.password,
            "button": "login",
            "__RequestVerificationToken": verification_token,
            "RememberLogin": "false",
        }

        headers = {
            "Origin": "null",
            "Referer": login_url,
            "Content-Type": "application/x-www-form-urlencoded",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "same-origin",
        }

        login_resp = self.session.post(login_url, data=form, headers=headers, allow_redirects=True)

        parsed_final = urllib.parse.urlparse(login_resp.url)
        qs = urllib.parse.parse_qs(parsed_final.query)

        if "code" not in qs:
            msg = qs.get("failedLogin", ["UNKNOWN ERROR"])[0]
            raise RuntimeError(f"SAS login failed: {msg}")

        authorization_code = qs["code"][0]

        # STEP 4 — Exchange code for tokens
        token_payload = {
            "client_id": self.config.client_id,
            "grant_type": "authorization_code",
            "code": authorization_code,
            "redirect_uri": self.config.redirect_uri,
            "code_verifier": self.code_verifier,
        }

        token_resp = self.session.post(self.config.token_url, data=token_payload)
        token_resp.raise_for_status()

        token = token_resp.json()

        self.session.headers.update({
            "authorization": f"Bearer {token['id_token']}"
        })

        return TokenSet(
            id_token=token['id_token'],
            refresh_token=token['refresh_token'],
            expires_at = time.time() + token['expires_in']
        )

class SignalrAuthenticator:

    def __init__(self, authenticator: SASAuthenticator, config: SASConfig, token_set: TokenSet):
        self.config = config
        self.session = authenticator.session
        self.token_set = token_set

    def authenticate(self) -> ConnectionInfo:
        """
        Call SignalR negotiate endpoint to get WebSocket connection details.
        
        Uses the authenticator's session to maintain any cookies from auth flow.
        Makes a POST request to the SignalR hub negotiate endpoint with the
        access token in the Authorization header.
        
        Args:
            token_set: Current token set containing access_token.
        
        Returns:
            ConnectionInfo with WebSocket URL, access token, and connection ID.
        
        Raises:
            RuntimeError: If negotiate response is missing url or accessToken fields.
            requests.HTTPError: If negotiate request fails.
        """

        response = self.session.get(
            "https://app-emvsas-turnout-prd-ause-001.azurewebsites.net/v1.8/Turnout/SignalR/GenerateSignalRTokenFE",
            params={
                "_url": "https://signalr-evmsas-prd-aue-001.service.signalr.net/client/?hub=emvsashub",
                "_userID": self.token_set.get_user_id(),
            }
        )
        # Signalr will respond with it's own JWT for authenticating
        signalr_token = response.text
        
        # Make negotiate request using authenticator's session
        response = self.session.post(
            self.config.signalr_negotiate_url,
            params={
                "negotiateVersion": 1,
                "hub": self.config.hub_name,
            },
            headers={
                "Authorization": f"Bearer {signalr_token}"
            }
        )
        response.raise_for_status()
        negotiate_data = response.json()

        return ConnectionInfo(
            url="wss://signalr-evmsas-prd-aue-001.service.signalr.net/client/",
            access_token=signalr_token,
            connection_id=negotiate_data.get("connectionToken", ""),
            hub_name=self.config.hub_name,
        )