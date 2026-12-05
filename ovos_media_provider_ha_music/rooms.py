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
"""Where to play: "... i stuen", "... in the kitchen", "... on the Sonos".

The rooms are Home Assistant's areas (their names and aliases) and the
speakers' own names, so nothing about the house is written here: only the
little words that come before a room in each language. A room said is cut
from what is searched for ("Kim Larsen i stuen" searches "Kim Larsen").

A spoken room may carry an ending its name in HA has not: Danish "stuen",
"køkkenet" for the areas "Stue", "Køkken"; Basque "egongelan" for
"Egongela" (Basque has no word before the room, the ending says "in").
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional

#: the words before a room, longest first
PREPOSITIONS = {
    "en": ["in the", "on the", "in my", "in", "on"],
    "da": ["inde i", "ude i", "oppe i", "nede i", "i", "på"],
    "de": ["in der", "in dem", "auf dem", "auf der", "im", "in", "auf"],
    "es": ["en el", "en la", "en los", "en las", "en"],
    "fr": ["dans le", "dans la", "dans les", "dans l'", "sur le", "sur la", "dans", "au", "à la", "sur"],
    "it": ["nella", "nello", "nel", "nell'", "sulla", "sul", "in"],
    "nl": ["in de", "in het", "op de", "op het", "in", "op"],
    "pt": ["na", "no", "nas", "nos", "em"],
    "ca": ["a la", "al", "a l'", "a", "en"],
    "gl": ["na", "no", "nas", "nos", "en"],
    "eu": [],
    "sv": ["inne i", "ute i", "uppe i", "nere i", "i", "på"],
    "nb": ["inne i", "ute i", "oppe i", "nede i", "i", "på"],
}
#: an ending a spoken room may have that its name in HA has not
MAX_ENDING = 4


def _lang(lang: str) -> str:
    return (lang or "en").replace("_", "-").split("-")[0].lower()


def norm(text: str) -> str:
    """Lower case, no punctuation, single spaces (accents kept: "køkken")."""
    text = unicodedata.normalize("NFC", str(text or "")).casefold()
    text = re.sub(r"[^\w' ]+", " ", text)
    return " ".join(text.split())


def _fits(spoken: str, name: str) -> bool:
    """A spoken room is a room's name, maybe with an ending (stuen = stue)."""
    if not name:
        return False
    if spoken == name:
        return True
    return (len(name) >= 3 and spoken.startswith(name)
            and len(spoken) - len(name) <= MAX_ENDING and " " not in spoken[len(name):])


def _places(players: list[dict], areas: list[dict]) -> list[tuple[str, str]]:
    """(name, speaker entity) for each area with a speaker and each speaker,
    longest names first."""
    by_area: dict[str, str] = {}
    for p in players:
        if p.get("area_id") and p["area_id"] not in by_area:
            by_area[p["area_id"]] = p["entity_id"]
    places = []
    for a in areas:
        entity = by_area.get(a.get("area_id"))
        if entity:
            for name in [a.get("name") or "", *(a.get("aliases") or [])]:
                if norm(name):
                    places.append((norm(name), entity))
    for p in players:
        if norm(p.get("name")):
            places.append((norm(p["name"]), p["entity_id"]))
    return sorted(places, key=lambda x: -len(x[0]))


def split_room(phrase: str, lang: str, players: list[dict],
               areas: list[dict]) -> tuple[str, Optional[str]]:
    """(what to search for, the speaker for the room said), or (phrase, None)
    when no room was said at the end."""
    words = norm(phrase).split()
    preps = [p.split() for p in PREPOSITIONS.get(_lang(lang), PREPOSITIONS["en"])]
    places = _places(players, areas)
    for n in (3, 2, 1):
        if len(words) <= n:
            continue
        spoken = " ".join(words[-n:])
        entity = next((e for name, e in places if _fits(spoken, name)), None)
        if entity is None:
            continue
        before = words[:-n]
        if not preps:                      # Basque: the ending says "in"
            return " ".join(before), entity
        for prep in sorted(preps, key=len, reverse=True):
            if len(before) > len(prep) and before[-len(prep):] == prep:
                return " ".join(before[:-len(prep)]), entity
    return phrase.strip(), None


def speaker_for(settings: dict[str, Any], players: list[dict],
                here: Optional[str]) -> Optional[str]:
    """When no room was said: the speaker in the room the device is in (if
    follow_room), else the one chosen in the control panel, else the only one."""
    known = {p["entity_id"] for p in players}
    if settings.get("follow_room", True) and here:
        in_room = [p for p in players if p.get("area_id") == here]
        if in_room:
            playing = [p for p in in_room if p.get("state") in ("playing", "paused")]
            return (playing or in_room)[0]["entity_id"]
    if settings.get("speaker") in known:
        return settings["speaker"]
    if len(players) == 1:
        return players[0]["entity_id"]
    return None
