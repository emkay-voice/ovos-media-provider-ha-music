"""The ovos-media player (ovos-plugin-manager 3), against the pretend link."""
import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

media = pytest.importorskip("ovos_plugin_manager.templates.media")
if not hasattr(media, "PlaybackEvent"):
    pytest.skip("needs ovos-plugin-manager 3", allow_module_level=True)

from ovos_media_provider_ha_music import common
from ovos_media_provider_ha_music.media import HAMusicMediaBackend

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_ha_music import PretendLink  # noqa: E402

PlaybackEvent = media.PlaybackEvent


@pytest.fixture
def bus(monkeypatch):
    bus = FakeBus()
    common.attach(bus)
    monkeypatch.setattr(common, "settings", lambda: dict(common.DEFAULTS))
    monkeypatch.setattr("ovos_media_provider_ha_music.player.settings", lambda: dict(common.DEFAULTS))
    yield bus
    common.attach(None)


def make(bus):
    backend = HAMusicMediaBackend({}, bus)      # as ovos-media makes it
    events = []
    backend.bind_event_reporter(lambda event, **data: events.append((event, data)))
    return backend, events


def test_a_remote_player_for_the_uris(bus):
    backend, _ = make(bus)
    assert isinstance(backend, media.RemoteAudioPlayerBackend)
    for uri in (common.make_uri("library://artist/7"), common.played_uri(common.make_uri("x://1"))):
        assert uri.split(":")[0] in backend.supported_uris()
    assert backend.get_track_length() is None and backend.get_track_position() is None


def test_plays_on_the_speaker_and_stops(bus):
    link = PretendLink(bus, here="kokken")
    backend, events = make(bus)
    uri = common.make_uri("library://artist/7", None, "artist")
    assert backend.load_track(uri, {"title": "Kim Larsen"})
    backend.play()
    play = [d for k, d in link.calls if k == "play"][-1]
    assert play["entity_id"] == "media_player.kokken" and play["uri"] == "library://artist/7"
    assert events == [(PlaybackEvent.TRACK_START, {"uri": uri})]
    backend.pause()
    backend.resume()
    assert [d["action"] for k, d in link.calls if k == "control"] == ["pause", "resume"]
    assert backend.track_info()["title"] == "Susan Himmelblå"
    assert backend.get_track_position() == 12500
    assert backend.get_track_length() == 200000
    backend.lower_volume()
    assert [d for k, d in link.calls if k == "control"][-1]["volume"] == 0.15
    backend.restore_volume()
    assert backend.stop() is True
    assert events[-1] == (PlaybackEvent.STOPPED, {"uri": uri})
    assert [d["action"] for k, d in link.calls if k == "control"][-1] == "stop"
    assert backend.stop() is False


def test_an_error_when_nothing_plays(bus):
    backend, events = make(bus)             # no link: no speaker answers
    uri = common.make_uri("library://artist/7")
    assert backend.load_track(uri)
    backend.play()
    assert events[-1][0] == PlaybackEvent.ERROR and events[-1][1]["uri"] == uri
    assert not backend.load_track("https://example.com/x.mp3")


def test_the_speaker_in_the_satellites_room(bus):
    link = PretendLink(bus, here="kokken")
    backend, _ = make(bus)
    bus.emit(Message("ovos.common_play.play", {}, {"source": "satellite::stue"}))
    assert backend._peer == "satellite::stue"
    backend.load_track(common.make_uri("library://artist/7", "media_player.stue", "artist"))
    backend.play()
    assert [d for k, d in link.calls if k == "play"][-1]["entity_id"] == "media_player.stue"
