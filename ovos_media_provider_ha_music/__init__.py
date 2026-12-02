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
"""Music Assistant through Home Assistant, for OpenVoiceOS.

"Play Kim Larsen in the living room": OCP asks this provider, which searches
Music Assistant through the device's link to Home Assistant (ovos.ha.music.*,
answered by ovos-phal-plugin-ha-link, or by Emkay's page), and the result
plays on a Music Assistant speaker (player.py). Music Assistant's address and
token are never needed: HA's own Music Assistant integration does the talking.

Three parts, in three entry points:

- HAMusicProvider (opm.media.provider "ha-music"): the search
- HAMusicExtractor (opm.ocp.extractor): tells OCP that a result's uri,
  ``ha-music////:<Music Assistant's uri>/<speaker>/<kind>``, can be played
- the player (mycroft.plugin.audioservice, backend.py): plays it on the
  speaker, and pause, stop and next control the speaker. Where no ovos-audio
  runs (Emkay Home), player.HAMusicPlayer listens to OCP itself.

Until Home Assistant and Music Assistant are there, the provider finds
nothing, and costs nothing but one question to the link a minute.
"""
from __future__ import annotations

import time
from typing import ClassVar, List, Optional, Set

from mediavocab import Release, Signals
from ovos_plugin_manager.templates.media_provider import MediaProvider
from ovos_plugin_manager.templates.ocp import OCPStreamExtractor
from ovos_utils import classproperty
from ovos_utils.log import LOG

from .compat import providers_are_media_skills
from .common import NAME, SEI, ask, played_uri, read_uri, settings
from .results import media_types_for, to_releases
from .rooms import split_room

#: how long to remember the speakers (and that there are none)
PLAYERS_SECONDS = 60


class HAMusicProvider(MediaProvider):
    """Search Music Assistant, through Home Assistant."""

    name: ClassVar[str] = NAME

    def __init__(self, config: Optional[dict] = None):
        super().__init__(config)
        providers_are_media_skills()     # until OCP has its fix (compat.py)
        self.limit = int(self.config.get("max_results", 5))
        self._players: Optional[dict] = None
        self._players_at = 0.0

    def players(self) -> dict:
        """The link's answer to ovos.ha.music.players, kept a minute."""
        if self._players is None or time.monotonic() - self._players_at > PLAYERS_SECONDS:
            self._players = ask("players", timeout=2)
            self._players_at = time.monotonic()
        return self._players

    def search(self, signals: Signals, lang: str = "en-us", *,
               supported_playback_types: Optional[Set[str]] = None,
               blocked_genres: Optional[Set[str]] = None,
               region: Optional[str] = None,
               session_id: Optional[str] = None) -> List[Release]:
        phrase = (signals.title or "").strip()
        if not phrase:
            return []          # "play music": nothing to look for
        if supported_playback_types and "audio" not in supported_playback_types:
            return []
        players = self.players()
        if not players.get("available"):
            return []
        query, speaker = split_room(phrase, lang, players.get("players") or [],
                                    players.get("areas") or [])
        if not query:
            return []
        answer = ask("search", {"query": query, "limit": self.limit,
                                "media_types": media_types_for(signals.medium)}, timeout=10)
        if answer.get("error"):
            LOG.info(f"ha-music: search {query!r}: {answer['error']}")
            return []
        return to_releases(answer.get("results") or {}, query, speaker)


class HAMusicExtractor(OCPStreamExtractor):
    """Tells OCP (and ovos-audio) that "ha-music//" is known here. The
    player plays the uri itself; the extracted form only drops the slashes."""

    @classproperty
    def supported_seis(cls) -> List[str]:
        return [SEI]

    def validate_uri(self, uri) -> bool:
        return isinstance(uri, str) and uri.startswith(SEI + "//") and read_uri(uri) is not None

    def extract_stream(self, uri, video=True):
        return {"uri": played_uri(uri)}


__all__ = ["HAMusicProvider", "HAMusicExtractor", "settings"]
