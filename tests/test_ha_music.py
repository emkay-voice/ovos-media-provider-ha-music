"""The provider, the player and the backend, against a pretend link."""
import pytest
from mediavocab import MediaType, Signals
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_media_provider_ha_music import HAMusicExtractor, HAMusicProvider, common
from ovos_media_provider_ha_music.backend import HAMusicBackend
from ovos_media_provider_ha_music.player import HAMusicPlayer
from ovos_media_provider_ha_music.results import score, to_releases
from ovos_media_provider_ha_music.rooms import speaker_for, split_room

PLAYERS = [
    {"entity_id": "media_player.stue", "name": "Stue højttaler", "area_id": "stue", "area": "Stue",
     "state": "idle", "config_entry_id": "ma1"},
    {"entity_id": "media_player.kokken", "name": "Køkken", "area_id": "kokken", "area": "Køkken",
     "state": "idle", "config_entry_id": "ma1"},
    {"entity_id": "media_player.sonos", "name": "Sonos", "area_id": None, "area": "",
     "state": "idle", "config_entry_id": "ma1"},
]
AREAS = [
    {"area_id": "stue", "name": "Stue", "aliases": ["dagligstuen"]},
    {"area_id": "kokken", "name": "Køkken", "aliases": []},
    {"area_id": "living", "name": "Living room", "aliases": []},
]
RESULTS = {
    "artists": [{"media_type": "artist", "uri": "library://artist/7", "name": "Kim Larsen",
                 "image": "https://img/kim.jpg"}],
    "tracks": [{"media_type": "track", "uri": "spotify://track/1", "name": "Susan Himmelblå",
                "artists": [{"name": "Gasolin'"}], "album": {"name": "Gas 5"}},
               {"media_type": "track", "uri": "library://track/9", "name": "Kim",
                "artists": [{"name": "Someone"}]}],
    "radio": [],
}


class PretendLink:
    """Answers ovos.ha.music.* on a FakeBus as the link does."""

    def __init__(self, bus, here="stue"):
        self.calls = []
        self.here = here
        for kind in ("players", "search", "play", "control", "state"):
            bus.on(f"ovos.ha.music.{kind}", lambda m, k=kind: self.answer(bus, k, m))

    def answer(self, bus, kind, message):
        self.calls.append((kind, message.data))
        data = {"players": {"available": True, "error": None, "players": PLAYERS, "areas": AREAS,
                            "here": self.here},
                "search": {"results": RESULTS},
                "play": {"ok": True}, "control": {"ok": True},
                "state": {"state": "playing", "title": "Susan Himmelblå", "artist": "Gasolin'",
                          "volume": 0.5, "position": 12.5, "duration": 200}}[kind]
        bus.emit(message.response(data))


@pytest.fixture
def bus(monkeypatch):
    bus = FakeBus()
    common.attach(bus)
    monkeypatch.setattr(common, "settings", lambda: dict(common.DEFAULTS))
    monkeypatch.setattr("ovos_media_provider_ha_music.player.settings", lambda: dict(common.DEFAULTS))
    yield bus
    common.attach(None)


# --- the room said -------------------------------------------------------------

@pytest.mark.parametrize("lang,phrase,query,speaker", [
    ("da-DK", "Kim Larsen i stuen", "kim larsen", "media_player.stue"),
    ("da-DK", "noget jazz i køkkenet", "noget jazz", "media_player.kokken"),
    ("da-DK", "Gasolin i dagligstuen", "gasolin", "media_player.stue"),
    ("da-DK", "Gasolin på sonos", "gasolin", "media_player.sonos"),
    ("en-US", "some jazz in the stue", "some jazz", "media_player.stue"),
    ("da-DK", "Kim Larsen", "Kim Larsen", None),
    ("da-DK", "stuen", "stuen", None),                      # only a room: nothing left
    ("da-DK", "Natten i Stueetagen", "Natten i Stueetagen", None),   # not an ending
    ("en-US", "Living in the Stue", "living", "media_player.stue"),
    ("sv-SE", "lite jazz i stuen", "lite jazz", "media_player.stue"),
    ("nb-NO", "noe jazz på sonos", "noe jazz", "media_player.sonos"),
])
def test_split_room(lang, phrase, query, speaker):
    assert split_room(phrase, lang, PLAYERS, AREAS) == (query, speaker)


def test_basque_has_no_word_before_the_room():
    areas = [{"area_id": "stue", "name": "Sukalde", "aliases": []}]
    assert split_room("jazza sukaldean", "eu-ES", PLAYERS, areas) == ("jazza", "media_player.stue")


def test_speaker_when_no_room_was_said():
    defaults = dict(common.DEFAULTS)
    assert speaker_for(defaults, PLAYERS, "kokken") == "media_player.kokken"
    assert speaker_for({**defaults, "speaker": "media_player.sonos"}, PLAYERS, "nowhere") == "media_player.sonos"
    assert speaker_for({**defaults, "follow_room": False, "speaker": "media_player.sonos"},
                       PLAYERS, "kokken") == "media_player.sonos"
    assert speaker_for(defaults, PLAYERS, None) is None          # three to choose from
    assert speaker_for(defaults, PLAYERS[:1], None) == "media_player.stue"


# --- results ---------------------------------------------------------------------

def test_uri_round_trip():
    uri = common.make_uri("spotify://track/1?x=1", "media_player.stue", "track")
    assert uri.startswith("ha-music////:")
    assert common.read_uri(uri) == {"uri": "spotify://track/1?x=1", "speaker": "media_player.stue",
                                    "media_type": "track"}
    assert common.read_uri("ha-music//:" + uri[len("ha-music////:"):])["uri"] == "spotify://track/1?x=1"
    assert common.read_uri(common.make_uri("library://artist/7"))["speaker"] == "auto"
    assert common.read_uri("https://example.com/x.mp3") is None


def test_results_are_scored_and_the_artist_comes_first():
    releases = to_releases(RESULTS, "kim larsen", "media_player.stue")
    assert releases[0].work.title == "Kim Larsen" and releases[0].match_confidence > 0.95
    assert releases[0].work.media_type == MediaType.MUSIC
    assert common.read_uri(releases[0].uri)["speaker"] == "media_player.stue"
    assert all(r.work.title != "Susan Himmelblå" for r in releases)   # not asked for
    assert score(RESULTS["tracks"][0], "gasolin susan himmelblå") > 0.9


# --- the provider ------------------------------------------------------------------

def test_search_through_the_link(bus):
    link = PretendLink(bus)
    got = HAMusicProvider().search(Signals(title="Kim Larsen i stuen", medium=MediaType.MUSIC), "da-DK")
    assert got and got[0].work.title == "Kim Larsen"
    assert common.read_uri(got[0].uri) == {"uri": "library://artist/7", "speaker": "media_player.stue",
                                           "media_type": "artist"}
    search = [d for k, d in link.calls if k == "search"][0]
    assert search["query"] == "kim larsen"
    assert search["media_types"] == ["artist", "album", "track", "playlist"]


def test_nothing_without_a_link(bus):
    assert HAMusicProvider().search(Signals(title="jazz"), "en-US") == []


def test_nothing_for_a_bare_request(bus):
    PretendLink(bus)
    assert HAMusicProvider().search(Signals(title=""), "en-US") == []


def test_the_extractor_knows_the_uris():
    uri = common.make_uri("library://artist/7")
    ex = HAMusicExtractor()
    assert "ha-music" in ex.supported_seis
    assert ex.validate_uri(uri) and not ex.validate_uri("https://x")
    played = ex.extract_stream(uri)["uri"]
    assert not played.startswith("ha-music//") and common.read_uri(played) == common.read_uri(uri)


# --- playing -------------------------------------------------------------------------

def test_the_backend_plays_on_the_speaker(bus):
    link = PretendLink(bus, here="kokken")
    backend = HAMusicBackend({}, bus)
    assert "ha-music////" in backend.supported_uris()
    started = []
    backend.set_track_start_callback(started.append)
    uri = common.make_uri("library://artist/7", None, "artist")
    backend.add_list([uri])
    backend.load_track(uri)
    backend.play()
    play = [d for k, d in link.calls if k == "play"][-1]
    assert play == {"entity_id": "media_player.kokken", "uri": "library://artist/7",
                    "media_type": "artist", "enqueue": "replace", "radio_mode": False}
    assert started == [uri]
    backend.pause()
    backend.next()
    assert [d["action"] for k, d in link.calls if k == "control"] == ["pause", "next"]
    assert backend.track_info()["title"] == "Susan Himmelblå"
    assert backend.get_track_position() == 12500
    # ducks only in the same room: the speaker is in the kitchen, and so is the device
    backend.lower_volume()
    assert [d for k, d in link.calls if k == "control"][-1] == {
        "entity_id": "media_player.kokken", "action": "volume", "volume": 0.15}
    backend.restore_volume()
    assert [d for k, d in link.calls if k == "control"][-1]["volume"] == 0.5
    assert backend.stop() is True


def test_no_duck_in_another_room(bus):
    link = PretendLink(bus, here="kokken")
    player = HAMusicPlayer(bus)
    assert player.play(common.make_uri("library://artist/7", "media_player.stue", "artist"))
    player.duck()
    assert not [d for k, d in link.calls if k == "control"]


def test_listening_without_ovos_audio(bus):
    link = PretendLink(bus, here="stue")
    player = HAMusicPlayer(bus)
    player.listen_audio_service()
    heard = []
    bus.on("mycroft.audio.playing_track", lambda m: heard.append(m))
    uri = common.make_uri("library://artist/7", None, "artist")
    bus.emit(Message("mycroft.audio.service.play", {"tracks": [uri]},
                     {"source": "Emkay::abc::Køkken::sess"}))
    assert [d for k, d in link.calls if k == "play"][-1]["entity_id"] == "media_player.stue"
    assert [d for k, d in link.calls if k == "players"][-1] == {"peer": "Emkay::abc::Køkken::sess"}
    assert heard
    bus.emit(Message("mycroft.audio.service.play", {"tracks": ["https://x/y.mp3"]}))
    assert len([k for k, d in link.calls if k == "play"]) == 1     # not ours
    bus.emit(Message("mycroft.audio.service.stop"))
    assert [d["action"] for k, d in link.calls if k == "control"] == ["stop"]


def test_the_panel(bus):
    PretendLink(bus)
    HAMusicPlayer(bus)
    got = []
    bus.on("ovos.ha_music.status.response", lambda m: got.append(m.data))
    bus.on("ovos.ha_music.players.response", lambda m: got.append(m.data))
    bus.emit(Message("ovos.ha_music.status"))
    bus.emit(Message("ovos.ha_music.players"))
    assert got[0]["ha"] and got[0]["ma"] and got[0]["speakers"] == 3 and got[0]["here"] == "Stue"
    assert got[1]["players"][0]["label"] == "Stue højttaler (Stue)"


def test_no_home_assistant_in_emkay_home(bus):
    HAMusicPlayer(bus, link_running=lambda: False)
    got = HAMusicProvider().players()
    assert got["error"] == "no_home_assistant"


def test_ovos_media_messages_too(bus):
    link = PretendLink(bus, here="stue")
    player = HAMusicPlayer(bus)
    player.listen_audio_service()
    uri = common.make_uri("library://artist/7", "media_player.kokken", "artist")
    bus.emit(Message("ovos.common_play.play", {"media": {"uri": uri}, "playlist": []}))
    assert [d for k, d in link.calls if k == "play"][-1]["entity_id"] == "media_player.kokken"
    bus.emit(Message("ovos.common_play.pause"))
    assert [d["action"] for k, d in link.calls if k == "control"] == ["pause"]


@pytest.mark.parametrize("stop", ["mycroft.stop", "ovos.stop"])
def test_a_stop_under_either_name(bus, stop):
    link = PretendLink(bus, here="stue")
    player = HAMusicPlayer(bus)
    player.listen_audio_service()
    handled = []
    bus.on("mycroft.stop.handled", lambda m: handled.append(m.data))
    bus.emit(Message("mycroft.audio.service.play", {"tracks": [common.make_uri("library://artist/7", None, "artist")]}))
    bus.emit(Message(stop))
    assert [d["action"] for k, d in link.calls if k == "control"] == ["stop"]
    assert handled == [{"by": "ha-music"}]
