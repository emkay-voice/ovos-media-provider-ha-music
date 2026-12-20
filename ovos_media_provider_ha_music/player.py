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
"""Playing on a Music Assistant speaker, and the control panel's page.

HAMusicPlayer does the work for both ways a result reaches it:

- ovos-audio, with backend.py's backend (a device, Emkay): ovos-audio picks
  the backend for the result's uri and hands it play, pause, stop, next...
- no ovos-audio (Emkay Home: OVOS in the house plays nothing itself):
  listen_audio_service() takes OCP's mycroft.audio.service.* messages for
  these uris directly.

The speaker: the one for the room said (in the uri, chosen by the provider),
else the one in the room the asking device is placed in in Home Assistant,
else the one chosen in the control panel, else the only one there is.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Optional

from ovos_bus_client.message import Message
from ovos_bus_names import is_name, on_both
from ovos_utils.log import LOG

from .common import AUTO, LINK, PANEL, ask, attach, read_uri, settings
from .rooms import speaker_for

#: the speaker's volume while the device listens or speaks, in the same room
DUCK = 0.3
#: how long a device's area is remembered
HERE_SECONDS = 60


class HAMusicPlayer:
    def __init__(self, bus, link_running: Optional[Callable[[], bool]] = None):
        self.bus = bus
        attach(bus)
        #: Emkay Home: is the link to HA running? When not, nothing else
        #: answers ovos.ha.music.*, so this does, at once, with "no HA"
        self.link_running = link_running
        self.current: Optional[dict[str, Any]] = None   # {entity_id, area_id, uri, peer}
        self._ducked: Optional[float] = None            # the volume before ducking
        self._here: dict[str, tuple[float, dict]] = {}  # peer -> (when, players answer)
        self._listening = False
        for kind in ("status", "players", "reload"):
            bus.on(PANEL + kind, lambda m, k=kind: self._panel(k, m))
        if link_running is not None:
            for kind in ("players", "search", "play", "control", "state"):
                bus.on(LINK + kind, lambda m, k=kind: self._no_link(k, m))

    # --- the speaker -------------------------------------------------------

    def _ask(self, kind: str, data: Optional[dict] = None, timeout: float = 5) -> dict:
        return ask(kind, data, timeout=timeout, bus=self.bus)

    def players(self, peer: Optional[str] = None) -> dict:
        """The link's speakers, with `here` for the device `peer` (a HiveMind
        satellite), or this one."""
        key = peer or ""
        kept = self._here.get(key)
        if kept and time.monotonic() - kept[0] < HERE_SECONDS:
            return kept[1]
        answer = self._ask("players", {"peer": peer} if peer else {}, timeout=3)
        if answer.get("available"):
            self._here[key] = (time.monotonic(), answer)
        return answer

    def choose(self, speaker: str, peer: Optional[str] = None) -> Optional[dict]:
        """The speaker to play on, as {entity_id, area_id}, or None."""
        players = self.players(peer)
        found = players.get("players") or []
        if speaker and speaker != AUTO:
            entity = speaker
        else:
            entity = speaker_for(settings(), found, players.get("here"))
        for p in found:
            if p["entity_id"] == entity:
                return {"entity_id": entity, "area_id": p.get("area_id"),
                        "here": players.get("here")}
        return None

    # --- playing -------------------------------------------------------------

    def play(self, uri: Any, peer: Optional[str] = None) -> bool:
        """Play a result's uri; False when it can't (no speaker, HA said no)."""
        parts = read_uri(uri)
        if parts is None:
            return False
        target = self.choose(parts["speaker"], peer)
        if target is None:
            LOG.warning("ha-music: no speaker to play on (choose one in the control panel)")
            return False
        answer = self._ask("play", {"entity_id": target["entity_id"], "uri": parts["uri"],
                                    "media_type": parts["media_type"] or None,
                                    "enqueue": "replace",
                                    "radio_mode": bool(settings().get("radio_mode"))}, timeout=10)
        if answer.get("error"):
            LOG.warning(f"ha-music: could not play {parts['uri']}: {answer['error']}")
            return False
        self.current = {**target, "uri": uri, "peer": peer}
        self._ducked = None
        LOG.info(f"ha-music: playing {parts['uri']} on {target['entity_id']}")
        return True

    def control(self, action: str, volume: Optional[float] = None) -> bool:
        if not self.current:
            return False
        data = {"entity_id": self.current["entity_id"], "action": action}
        if volume is not None:
            data["volume"] = volume
        return not self._ask("control", data).get("error")

    def stop(self) -> bool:
        was = self.current is not None
        if was:
            self.control("stop")
        self.current = None
        self._ducked = None
        return was

    def state(self) -> dict:
        if not self.current:
            return {}
        answer = self._ask("state", {"entity_id": self.current["entity_id"]}, timeout=3)
        return {} if answer.get("error") else answer

    def _same_room(self, peer: Optional[str] = None) -> bool:
        """Is the speaker in the room of the device that listens or speaks?"""
        if not self.current or not self.current.get("area_id"):
            return False
        here = self.players(peer).get("here") if peer != self.current.get("peer") \
            else self.current.get("here")
        return bool(here) and here == self.current["area_id"]

    def duck(self, peer: Optional[str] = None) -> None:
        """Lower the speaker while the device listens or speaks, if it is in
        the same room."""
        if self._ducked is not None or not settings().get("duck", True) or not self._same_room(peer):
            return
        volume = self.state().get("volume")
        if isinstance(volume, (int, float)) and volume > 0:
            self._ducked = float(volume)
            self.control("volume", round(volume * DUCK, 3))

    def unduck(self) -> None:
        if self._ducked is not None:
            volume, self._ducked = self._ducked, None
            self.control("volume", volume)

    # --- without ovos-audio (Emkay Home) -----------------------------------------

    def listen_audio_service(self) -> None:
        """Take OCP's audio messages for these uris (no ovos-audio here): the
        classic ones OCP sends when no player answers it (mycroft.audio.service.*),
        and ovos-media's (ovos.common_play.*), should OCP send those."""
        if self._listening:
            return
        self._listening = True
        on = self.bus.on
        on("mycroft.audio.service.play", self._on_play)
        on("ovos.common_play.play", self._on_play)
        for prefix in ("mycroft.audio.service.", "ovos.common_play."):
            on(prefix + "pause", lambda m: self.current and self.control("pause"))
            on(prefix + "resume", lambda m: self.current and self.control("resume"))
            on(prefix + "next", lambda m: self.current and self.control("next"))
            on(prefix + "stop", self._on_stop)
        on("mycroft.audio.service.prev", lambda m: self.current and self.control("previous"))
        on("ovos.common_play.previous", lambda m: self.current and self.control("previous"))
        on("mycroft.audio.service.track_info", self._on_track_info)
        # the old names and the ovos.* ones (ovos-bus-names), once
        on_both(self.bus, "mycroft.stop", self._on_stop)
        on_both(self.bus, "recognizer_loop:record_begin", lambda m: self.current and self.duck(m.context.get("source")))
        on_both(self.bus, "recognizer_loop:record_end", lambda m: self.unduck())
        on_both(self.bus, "recognizer_loop:audio_output_end", lambda m: self.unduck())

    def _on_play(self, message: Message) -> None:
        tracks = message.data.get("tracks") or \
            [(message.data.get("media") or {}).get("uri")]
        if not tracks or read_uri(tracks[0]) is None:
            return                 # not ours
        uri = tracks[0]
        peer = message.context.get("source") if isinstance(message.context.get("source"), str) else None
        if self.play(uri, peer):
            self.bus.emit(message.forward("mycroft.audio.playing_track", {"track": uri}))
        else:
            self.bus.emit(message.forward("mycroft.audio.queue_end"))

    def _on_stop(self, message: Message) -> None:
        if self.stop():
            self.bus.emit(message.forward("mycroft.audio.queue_end"))
            if is_name(message.msg_type, "mycroft.stop"):
                self.bus.emit(message.forward("mycroft.stop.handled", {"by": "ha-music"}))

    def _on_track_info(self, message: Message) -> None:
        if not self.current:
            return
        s = self.state()
        self.bus.emit(message.reply("mycroft.audio.service.track_info_reply",
                                    {"title": s.get("title", ""), "artist": s.get("artist", ""),
                                     "album": s.get("album", ""), "image": s.get("image", ""),
                                     "name": s.get("title", "")}))

    # --- the control panel's page, and "no HA" for Emkay Home ---------------------

    def status(self) -> dict:
        players = self._ask("players", timeout=3)
        found = players.get("players") or []
        error = players.get("error")
        chosen = settings().get("speaker")
        name = next((p["name"] for p in found if p["entity_id"] == chosen), "")
        here = players.get("here")
        here_name = next((a["name"] for a in players.get("areas") or [] if a["area_id"] == here), "")
        return {"ha": error not in ("no_link", "no_home_assistant"),
                "ma": bool(players.get("available")),
                "error": error or "", "speakers": len(found), "speaker_name": name,
                "here": here_name, "playing": bool(self.current),
                "playing_on": (self.current or {}).get("entity_id", "")}

    def _panel(self, kind: str, message: Message) -> None:
        if kind == "players":
            players = self._ask("players", timeout=3)
            data = {"players": [{**p, "label": f"{p['name']} ({p['area']})" if p.get("area") else p["name"]}
                                for p in players.get("players") or []]}
        else:          # status, and reload: the settings are read when they're used
            self._here.clear()
            data = self.status()
        self.bus.emit(message.response(data))

    def _no_link(self, kind: str, message: Message) -> None:
        if self.link_running is None or self.link_running():
            return     # the link answers
        data = {"available": False, "error": "no_home_assistant", "players": [], "areas": [],
                "here": None} if kind == "players" else {"error": "no_home_assistant"}
        self.bus.emit(message.response(data))
