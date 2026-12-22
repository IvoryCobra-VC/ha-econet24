"""Sign-in: only a real rejection may count as a wrong password."""
from __future__ import annotations

import aiohttp
from aiohttp import web
import pytest

from custom_components.econet24_cloud import api


@pytest.fixture
async def site(socket_enabled, monkeypatch):
    """A tiny fake econet24.com whose login answers can be set per test."""
    cfg = {"get": 200, "post": 200, "ok": False}

    async def login_get(request):
        r = web.Response(status=cfg["get"], text="form")
        r.set_cookie("csrftoken", "tok")
        return r

    async def login_post(request):
        if cfg["ok"]:
            raise web.HTTPFound("/")
        return web.Response(status=cfg["post"], text="form")

    async def home(request):
        return web.Response(text="home")

    async def devices(request):
        return web.json_response({"items": [{"uid": "A"}]})

    app = web.Application()
    app.router.add_get("/login/", login_get)
    app.router.add_post("/login/", login_post)
    app.router.add_get("/", home)
    app.router.add_get("/aweb/d/dev/v2/list", devices)
    runner = web.AppRunner(app)
    await runner.setup()
    server = web.TCPSite(runner, "127.0.0.1", 0)
    await server.start()
    port = runner.addresses[0][1]
    monkeypatch.setattr(api, "BASE_URL", f"http://127.0.0.1:{port}")
    session = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True))
    yield cfg, api.Econet24Client(session, "u", "p")
    await session.close()
    await runner.cleanup()


async def test_good_login(site):
    cfg, client = site
    cfg["ok"] = True
    assert await client.devices() == [{"uid": "A"}]


async def test_rejected_password_is_auth_error(site):
    """econet24 answers a wrong password with HTTP 200 and the login form again."""
    _, client = site
    with pytest.raises(api.Econet24AuthError):
        await client.devices()


@pytest.mark.parametrize(("get", "post"), [(200, 403), (200, 429), (200, 503), (503, 403), (429, 200)])
async def test_server_trouble_is_not_auth_error(site, get, post):
    cfg, client = site
    cfg.update(get=get, post=post)
    with pytest.raises(api.Econet24Error) as err:
        await client.devices()
    assert not isinstance(err.value, api.Econet24AuthError)
