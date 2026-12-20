import requests

from .errors import AuthError, AuthNetworkError, AccountNotOwnMinecraft

_TIMEOUT = 30

_XSTS_ERRORS = {
    2148916233: "This Microsoft account has no Xbox account. Log in once at xbox.com to create one.",
    2148916235: "Xbox Live is not available in your country.",
    2148916236: "This account needs adult verification (South Korea).",
    2148916237: "This account needs adult verification (South Korea).",
    2148916238: "This is a child account. An adult has to add it to a Microsoft family.",
}


def _post(url: str, payload: dict) -> requests.Response:
    try:
        return requests.post(url, json=payload, headers={"Accept": "application/json"}, timeout=_TIMEOUT)
    except requests.RequestException as e:
        raise AuthNetworkError(f"Could not reach {url}: {e}")


def _xbox_live_token(ms_access_token: str) -> str:
    response = _post("https://user.auth.xboxlive.com/user/authenticate", {
        "Properties": {
            "AuthMethod": "RPS",
            "SiteName": "user.auth.xboxlive.com",
            "RpsTicket": f"d={ms_access_token}",
        },
        "RelyingParty": "http://auth.xboxlive.com",
        "TokenType": "JWT",
    })
    if not response.ok:
        raise AuthError(f"Xbox Live login failed ({response.status_code}).")
    return response.json()["Token"]


def _xsts_token(xbl_token: str) -> tuple[str, str]:
    """Returns (xsts token, user hash)."""
    response = _post("https://xsts.auth.xboxlive.com/xsts/authorize", {
        "Properties": {"SandboxId": "RETAIL", "UserTokens": [xbl_token]},
        "RelyingParty": "rp://api.minecraftservices.com/",
        "TokenType": "JWT",
    })
    if response.status_code == 401:
        try:
            code: int = response.json().get("XErr")
            # Set the message to the message from _XSTS_ERRORS if the code is known, otherwise use a generic message with the code.
            message = _XSTS_ERRORS.get(code) or f"Xbox authorization was denied (XSTS XErr {code})."
        except requests.exceptions.JSONDecodeError:
            message = "Xbox authorization was denied."
        raise AuthError(message)

    if not response.ok:
        raise AuthError(f"Xbox authorization failed ({response.status_code}).")
    data = response.json()
    return data["Token"], data["DisplayClaims"]["xui"][0]["uhs"]


def _minecraft_token(xsts_token: str, user_hash: str) -> str:
    response = _post("https://api.minecraftservices.com/authentication/login_with_xbox", {
        "identityToken": f"XBL3.0 x={user_hash};{xsts_token}",
    })
    if response.status_code == 403:
        raise AuthError("Minecraft services rejected the app registration. Has Mojang approved your Azure app?")
    if not response.ok:
        raise AuthError(f"Minecraft login failed ({response.status_code}).")
    return response.json()["access_token"]


def _minecraft_profile(mc_token: str) -> dict:
    try:
        response = requests.get("https://api.minecraftservices.com/minecraft/profile",
                                headers={"Authorization": f"Bearer {mc_token}"}, timeout=_TIMEOUT)
    except requests.RequestException as e:
        raise AuthNetworkError(f"Could not load the Minecraft profile: {e}")
    if response.status_code == 404:
        raise AccountNotOwnMinecraft("This Microsoft account does not own Minecraft Java Edition.")
    if not response.ok:
        raise AuthError(f"Could not load the Minecraft profile ({response.status_code}).")
    return response.json()


def get_minecraft_account(ms_access_token: str) -> dict:
    """
    Microsoft token -> Xbox Live -> XSTS -> Minecraft token -> profile.
    Returns {"id", "name", "access_token"}, which is what launch_instance needs.
    """
    xbl_token = _xbox_live_token(ms_access_token)
    xsts_token, user_hash = _xsts_token(xbl_token)
    mc_token = _minecraft_token(xsts_token, user_hash)
    profile = _minecraft_profile(mc_token)
    return {"id": profile["id"], "name": profile["name"], "access_token": mc_token}
