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
"""The ovos-audio backend: a Music Assistant speaker, through Home Assistant.

ovos-audio picks a backend by the uri's type (the text before its first
colon): "ha-music////" is this one's. It is a remote backend - nothing plays
on the device itself - so pause, stop, next and the volume go to the speaker
(player.py). Installing the package is enough: autodetect() makes the one
backend, with no Audio.backends entry needed.
"""
from __future__ import annotations

from typing import List

from ovos_plugin_manager.templates.audio import RemoteAudioBackend
from ovos_utils.log import LOG

from .common import SEI, URI_PREFIX
from .player import HAMusicPlayer

BACKEND = "ha-music"


class HAMusicBackend(RemoteAudioBackend):
    def __init__(self, config=None, bus=None, name=BACKEND):
        super().__init__(config or {}, bus, name)
        self.player = HAMusicPlayer(self.bus)
        self._peer = None
        self.bus.on("mycroft.audio.service.play", self._remember_peer)

    def _remember_peer(self, message):
        """Who asked (a HiveMind satellite's peer), for "the speaker in my room"."""
        source = message.context.get("source")
        self._peer = source if isinstance(source, str) and "::" in source else None

    def supported_uris(self) -> List[str]:
        # the type of the uri OCP hands ovos-audio, before extraction
        return [URI_PREFIX.rstrip(":"), SEI + "//", SEI]

    def play(self, repeat=False):
        uri = self._now_playing
        if self.player.play(uri, self._peer):
            if self._track_start_callback:
                self._track_start_callback(uri)
        else:
            LOG.warning(f"ha-music: nothing played for {uri}")
            self.ocp_error()

    def stop(self) -> bool:
        return self.player.stop()

    def pause(self):
        self.player.control("pause")

    def resume(self):
        self.player.control("resume")

    def next(self):
        self.player.control("next")

    def previous(self):
        self.player.control("previous")

    def lower_volume(self):
        self.player.duck(self._peer)

    def restore_volume(self):
        self.player.unduck()

    def track_info(self) -> dict:
        s = self.player.state()
        return {"title": s.get("title", ""), "artist": s.get("artist", ""),
                "album": s.get("album", ""), "image": s.get("image", ""),
                "name": s.get("title", "")}

    def get_track_length(self) -> int:
        d = self.player.state().get("duration")
        return int(d * 1000) if isinstance(d, (int, float)) else 0

    def get_track_position(self) -> int:
        p = self.player.state().get("position")
        return int(p * 1000) if isinstance(p, (int, float)) else 0

    def set_track_position(self, milliseconds):
        pass   # Music Assistant's own seek is not offered through the link

    def shutdown(self):
        self.bus.remove("mycroft.audio.service.play", self._remember_peer)
        self.player.stop()
        super().shutdown()


def autodetect(config, bus):
    """OPM: one backend, whatever Audio.backends says."""
    return [HAMusicBackend({}, bus, BACKEND)]


load_service = autodetect
