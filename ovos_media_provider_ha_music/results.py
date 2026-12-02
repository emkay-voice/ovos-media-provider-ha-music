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
"""Music Assistant's search answer (through HA's music_assistant.search) as
mediavocab Releases, scored against what was asked for.

The answer has a list per kind: artists, albums, tracks, playlists, radio,
podcasts, audiobooks; each item has media_type, uri, name, image and, for
albums and tracks, its artists (and a track its album).
"""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any, Optional

from mediavocab import MediaType, Release, Work

from .common import make_uri
from .rooms import norm

KINDS = {
    "artist": MediaType.MUSIC,
    "album": MediaType.MUSIC,
    "track": MediaType.MUSIC,
    "playlist": MediaType.PLAYLIST,
    "radio": MediaType.RADIO,
    "podcast": MediaType.PODCAST,
    "audiobook": MediaType.AUDIOBOOK,
}
#: what to ask Music Assistant for, by what was asked for
SEARCH_FOR = {
    MediaType.MUSIC: ["artist", "album", "track", "playlist"],
    MediaType.PLAYLIST: ["playlist"],
    MediaType.RADIO: ["radio"],
    MediaType.PODCAST: ["podcast"],
    MediaType.AUDIOBOOK: ["audiobook"],
}
#: between two equally good names: "Kim Larsen" is the artist before a track
#: called "Kim Larsen"
KIND_BONUS = {"artist": 0.04, "playlist": 0.03, "album": 0.02, "radio": 0.02}
PLATFORM = "music-assistant"


def media_types_for(medium: Optional[MediaType]) -> list[str]:
    """What to ask Music Assistant for: all of it when nothing particular was asked."""
    return SEARCH_FOR.get(medium, [])


def _similar(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def _artists(item: dict) -> list[str]:
    return [str(a.get("name")) for a in item.get("artists") or []
            if isinstance(a, dict) and a.get("name")]


def score(item: dict, query: str) -> float:
    """How well an item fits what was asked for, 0..1: its name, or its
    artist and name together ("Kim Larsen Susan Himmelblå")."""
    name = str(item.get("name") or "")
    best = _similar(name, query)
    for artist in _artists(item):
        best = max(best, _similar(f"{artist} {name}", query), _similar(f"{name} {artist}", query))
    if best:
        best = min(1.0, best + KIND_BONUS.get(item.get("media_type"), 0.0))
    return round(min(best, 0.99), 3)


def to_releases(answer: dict[str, Any], query: str, speaker: Optional[str] = None,
                least: float = 0.5) -> list[Release]:
    """The items worth offering, best first."""
    out = []
    for bucket in (answer or {}).values():
        if not isinstance(bucket, list):
            continue
        for item in bucket:
            if not isinstance(item, dict) or not item.get("uri") or not item.get("name"):
                continue
            kind = item.get("media_type")
            if kind not in KINDS:
                continue
            confidence = score(item, query)
            if confidence < least:
                continue
            artists = _artists(item)
            extra = {"ma_media_type": kind}
            if artists:
                extra["artist"] = " & ".join(artists)
            album = item.get("album")
            if isinstance(album, dict) and album.get("name"):
                extra["album"] = album["name"]
            image = item.get("image")
            out.append(Release(
                work=Work(title=str(item["name"]), media_type=KINDS[kind], extra=extra),
                uri=make_uri(str(item["uri"]), speaker, kind),
                image=image if isinstance(image, str) else "",
                platform=PLATFORM,
                match_confidence=confidence,
            ))
    out.sort(key=lambda r: -r.match_confidence)
    return out
