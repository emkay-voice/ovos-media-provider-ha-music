# Copyright 2026 emkay-voice
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""What the provider, the player and the control panel share: the bus to the
link, the settings, and the uri a result carries.

The link to Home Assistant answers ``ovos.ha.music.*`` (on a device and in
Emkay Home: ovos-phal-plugin-ha-link; in Emkay: the page, web/ha-music.js).
"""
from __future__ import annotations

import threading
from typing import Any, Optional
from urllib.parse import quote, unquote

from ovos_bus_client.message import Message
from ovos_utils.log import LOG

#: the provider's name: its entry point, and its settings, media_providers.ha-music
NAME = "ha-music"
#: the stream extractor id OCP checks a result's uri against ("ha-music//")
SEI = "ha-music"
#: what a result's uri starts with. Four slashes: OCP's result filter
#: (ovos-ocp-pipeline-plugin 1.5) checks "<sei>//" + "//" for the extractors
#: it finds itself, so "ha-music//" alone is dropped there; this passes both
#: that check and a fixed one. The colon after it makes ovos-audio's uri type
#: (the text before the first colon) "ha-music////", the player's.
URI_PREFIX = "ha-music////:"
LINK = "ovos.ha.music."
#: the control panel's page
PANEL = "ovos.ha_music."
AUTO = "auto"
DEFAULTS = {"speaker": "", "follow_room": True, "radio_mode": False, "duck": True}

_bus = None
_bus_lock = threading.Lock()


def attach(bus) -> None:
    """The bus to use in this process: the player's (ovos-audio's, or Emkay
    Home's), when it runs here. The provider uses it too."""
    global _bus
    _bus = bus


def get_bus():
    """The bus attached here, or a client of the messagebus of this OVOS (the
    provider runs in ovos-core, where no player is)."""
    global _bus
    with _bus_lock:
        if _bus is None:
            try:
                from ovos_bus_client import MessageBusClient
                bus = MessageBusClient()
                bus.run_in_thread()
                if not bus.connected_event.wait(10):
                    LOG.warning("ha-music: no messagebus")
                _bus = bus
            except Exception as e:  # noqa: BLE001 - no bus: nothing to ask
                LOG.warning(f"ha-music: no messagebus: {e}")
                return None
        return _bus


def ask(kind: str, data: Optional[dict] = None, timeout: float = 5,
        context: Optional[dict] = None, bus=None) -> dict[str, Any]:
    """Ask the link: ovos.ha.music.<kind>. {"error": "no_link"} when nothing
    answers (no link to Home Assistant on this OVOS)."""
    bus = bus or get_bus()
    if bus is None:
        return {"error": "no_link"}
    msg = Message(LINK + kind, data or {}, {"source": "ha-music", **(context or {})})
    try:
        reply = bus.wait_for_response(msg, LINK + kind + ".response", timeout=timeout)
    except Exception as e:  # noqa: BLE001
        LOG.debug(f"ha-music: {kind}: {e}")
        reply = None
    if reply is None:
        return {"error": "no_link"}
    return reply.data or {}


def settings() -> dict[str, Any]:
    """media_providers.ha-music, read now: from the OCP pipeline's own section
    when that has media_providers, as the pipeline itself reads them."""
    try:
        from ovos_config import Configuration
        config = Configuration()
    except Exception:  # noqa: BLE001
        return dict(DEFAULTS)
    ocp = ((config.get("intents") or {}).get("ovos-ocp-pipeline-plugin") or {})
    providers = ocp.get("media_providers")
    if not isinstance(providers, dict):
        providers = config.get("media_providers") or {}
    return {**DEFAULTS, **(providers.get(NAME) or {})}


def make_uri(ma_uri: str, speaker: Optional[str] = None, media_type: str = "") -> str:
    """The uri a result carries: Music Assistant's own uri, the speaker (or
    "auto": chosen when it plays) and Music Assistant's media type."""
    return f"{URI_PREFIX}{quote(ma_uri, safe='')}/{speaker or AUTO}/{media_type or ''}"


def played_uri(uri: str) -> str:
    """What the extractor makes of a result's uri: "ha-music:<the rest>".
    OCP's extractors run again for as long as a uri starts with "<sei>//",
    so the extracted one must not."""
    return SEI + ":" + uri[len(SEI):].lstrip("/").lstrip(":")


def read_uri(uri: Any) -> Optional[dict[str, str]]:
    """make_uri's parts, or None for any other uri. Also takes the extracted
    form (played_uri) and a uri with fewer slashes after "ha-music"."""
    if isinstance(uri, (list, tuple)):     # (uri, mime)
        uri = uri[0] if uri else None
    if not isinstance(uri, str) or not uri.startswith(SEI + ":") and not uri.startswith(SEI + "//"):
        return None
    rest = uri[len(SEI):].lstrip("/").lstrip(":")
    parts = rest.split("/")
    if len(parts) < 2 or not parts[0]:
        return None
    speaker = parts[1] or AUTO
    return {"uri": unquote(parts[0]), "speaker": speaker,
            "media_type": parts[2] if len(parts) > 2 else ""}
