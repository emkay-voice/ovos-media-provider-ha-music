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
"""The ovos-media player: a Music Assistant speaker, through Home Assistant.

The same speaker as backend.py, for ovos-media instead of ovos-audio. It is a
remote player, so ovos-media only loads it with an entry under
media.audio_players:

    "audio_players": {"ha-music": {"module": "ovos-media-audio-plugin-ha-music"}}

Nothing tells it when a speaker reaches the end of a track, so it reports the
start and a stop, and leaves the end to the speaker.
"""
from __future__ import annotations

from typing import List, Optional

from ovos_plugin_manager.templates.media import PlaybackEvent, RemoteAudioPlayerBackend
from ovos_utils.log import LOG

from .common import SEI, URI_PREFIX, read_uri
from .player import HAMusicPlayer


class HAMusicMediaBackend(RemoteAudioPlayerBackend):
    can_seek = False

    def __init__(self, config=None, bus=None):
        super().__init__(config=config, bus=bus)
        self.player = HAMusicPlayer(self.bus)
        self._uri: Optional[str] = None
        self._peer: Optional[str] = None
        self._playing = False
        self.bus.on("ovos.common_play.play", self._remember_peer)

    def _remember_peer(self, message):
        """Who asked (a HiveMind satellite's peer), for "the speaker in my room"."""
        source = message.context.get("source")
        self._peer = source if isinstance(source, str) and "::" in source else None

    def supported_uris(self) -> List[str]:
        # ovos-media picks a player by the text before the uri's first colon
        return [URI_PREFIX.rstrip(":"), SEI + "//", SEI]

    def load_track(self, uri: str, metadata: dict = None) -> bool:
        if read_uri(uri) is None:
            return False
        self._uri = uri
        self.meta = dict(metadata or {})
        return True

    def play(self):
        uri = self._uri
        if uri and self.player.play(uri, self._peer):
            self._playing = True
            self.report(PlaybackEvent.TRACK_START, uri=uri)
        else:
            LOG.warning(f"ha-music: nothing played for {uri}")
            self.report(PlaybackEvent.ERROR, error="nothing played", uri=uri or SEI)

    def _stop(self) -> bool:
        if not self._playing:
            return False
        self._playing = False
        self.player.stop()
        self.report_track_end(uri=self._uri)
        return True

    def pause(self):
        self.player.control("pause")

    def resume(self):
        self.player.control("resume")

    def lower_volume(self):
        self.player.duck(self._peer)

    def restore_volume(self):
        self.player.unduck()

    def track_info(self) -> dict:
        s = self.player.state() if self._playing else {}
        title = s.get("title") or self.meta.get("title", "")
        return {"title": title, "name": title,
                "artist": s.get("artist") or self.meta.get("artist", ""),
                "album": s.get("album") or self.meta.get("album", ""),
                "image": s.get("image") or self.meta.get("image", "")}

    def get_track_length(self) -> Optional[int]:
        if not self._playing:
            return None
        d = self.player.state().get("duration")
        return int(d * 1000) if isinstance(d, (int, float)) and d > 0 else -1

    def get_track_position(self) -> Optional[int]:
        if not self._playing:
            return None
        p = self.player.state().get("position")
        return int(p * 1000) if isinstance(p, (int, float)) else 0

    def shutdown(self):
        self.bus.remove("ovos.common_play.play", self._remember_peer)
        super().shutdown()
