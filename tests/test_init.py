"""Setup of the integration itself."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import custom_components.econet24_cloud as integration


async def test_card_url_uses_manifest_version(hass):
    manifest = json.loads((Path(integration.__file__).parent / "manifest.json").read_text())
    hass.http = Mock(async_register_static_paths=AsyncMock())
    with patch.object(integration, "add_extra_js_url") as add:
        assert await integration.async_setup(hass, {})
    assert f"?v={manifest['version']}-" in add.call_args.args[1]
