"""Client for the econet24 website's own v2 web API (unofficial).

ecoNET300 module firmware 3.23.x removed the local API, but econet24.com still
serves the device through these endpoints, which the website itself uses.
This client never calls the module-update endpoints.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aiohttp

from .const import BASE_URL

_LOGGER = logging.getLogger(__name__)
UA = "Mozilla/5.0 (Home Assistant econet24_cloud)"


class Econet24Error(Exception):
    """Generic API failure."""


class Econet24AuthError(Econet24Error):
    """Bad username or password."""


class Econet24Client:
    """Logs in with the econet24 web form and keeps the Django session cookie."""

    def __init__(self, session: aiohttp.ClientSession, username: str, password: str) -> None:
        self._http = session
        self._user = username
        self._password = password
        self._logged_in = False
        self._cfg_hash: dict[str, str] = {}
        self._login_lock = asyncio.Lock()

    def _csrf(self) -> str | None:
        for cookie in self._http.cookie_jar:
            if cookie.key == "csrftoken":
                return cookie.value
        return None

    async def login(self) -> None:
        self._http.cookie_jar.clear()
        try:
            async with self._http.get(f"{BASE_URL}/login/", headers={"User-Agent": UA}) as r:
                await r.read()
                if r.status != 200:
                    raise Econet24Error(f"login page HTTP {r.status}")
            async with self._http.post(
                f"{BASE_URL}/login/",
                headers={"Referer": f"{BASE_URL}/login/", "User-Agent": UA},
                data={"username": self._user, "password": self._password,
                      "csrfmiddlewaretoken": self._csrf() or ""},
            ) as r:
                await r.read()
                # A wrong password gives HTTP 200 and the login form again. Anything else
                # (403, 429, 5xx) is trouble at econet24, not a reason to ask for a new password.
                if r.status != 200:
                    raise Econet24Error(f"login HTTP {r.status}")
                if "/login" in str(r.url):
                    raise Econet24AuthError("econet24 rejected the username or password")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise Econet24Error(f"login failed: {err}") from err
        self._logged_in = True

    async def _ensure_login(self) -> None:
        async with self._login_lock:  # a poll and a write may both need it
            if not self._logged_in:
                await self.login()

    async def _get_json(self, path: str, params: dict[str, str] | None = None) -> Any:
        for attempt in (0, 1):
            await self._ensure_login()
            try:
                async with self._http.get(f"{BASE_URL}{path}", params=params,
                                          headers={"User-Agent": UA}) as r:
                    if r.status == 200 and "json" in r.headers.get("content-type", ""):
                        return await r.json()
                    status = r.status
            except (aiohttp.ClientError, TimeoutError) as err:
                raise Econet24Error(f"{path}: {err}") from err
            # Expired session redirects to the login page (HTML); log in again once.
            self._logged_in = False
            if attempt:
                raise Econet24Error(f"{path}: HTTP {status}")
        raise Econet24Error(path)  # unreachable

    async def devices(self) -> list[dict[str, Any]]:
        """Devices on the account: uid, name, type, soft{en300,module,panel}, state."""
        data = await self._get_json("/aweb/d/dev/v2/list")
        return data.get("items", [])

    async def params(self, uid: str) -> dict[str, Any]:
        """Current parameters: p.pro (live), p.prw (settings), p.h (config hash)."""
        data = await self._get_json("/aweb/d/parm/v2/getParm", {"uid": uid, "ver": "{}"})
        p = data.get("p")
        if not isinstance(p, dict):
            raise Econet24Error("getParm returned no parameters")
        if p.get("h"):
            self._cfg_hash[uid] = p["h"]
        return p

    async def write(self, uid: str, key: str, value: Any) -> None:
        """Queue a settings change. The controller applies it in ~20 s.

        If the session has expired, sign in again and retry once. A change that econet24
        itself refuses is not repeated.
        """
        for attempt in (0, 1):
            if not self._logged_in or uid not in self._cfg_hash:
                await self.params(uid)
            body = {"uid": uid, "cfgh": self._cfg_hash.get(uid, "")[:10],
                    "parmods": [{"p": key, "v": value}]}
            try:
                async with self._http.post(
                    f"{BASE_URL}/aweb/d/parm/v2/addModif", json=body,
                    headers={"X-CSRFToken": self._csrf() or "", "User-Agent": UA,
                             "Referer": f"{BASE_URL}/view/device/{uid}"},
                ) as r:
                    txt = await r.text()
                    status, url = r.status, str(r.url)
            except (aiohttp.ClientError, TimeoutError) as err:
                raise Econet24Error(f"write {key}: {err}") from err
            try:
                answer = json.loads(txt)
            except ValueError:
                answer = None
            mods = answer.get("mods") if isinstance(answer, dict) else None
            if (status == 200 and isinstance(mods, dict) and mods
                    and all(m.get("s") == "SUBM" for m in mods.values())):
                _LOGGER.debug("wrote %s = %s", key, json.dumps(value)[:80])
                return
            self._logged_in = False
            session_lost = status in (401, 403) or "/login" in url
            if attempt or not session_lost:
                raise Econet24Error(f"write {key} rejected: HTTP {status} {txt[:200]}")
