"""A result gets through OCP's filter, and ovos-audio hands it to this
backend. Needs ovos-ocp-pipeline-plugin and ovos-audio installed (skipped
otherwise)."""
import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_media_provider_ha_music import common


def test_ocp_keeps_the_results():
    pytest.importorskip("ocp_pipeline")
    from ocp_pipeline.opm import OCPPipelineMatcher
    from ovos_utils.ocp import MediaType, PlaybackType, dict2entry
    matcher = OCPPipelineMatcher(bus=FakeBus(), config={"legacy": True})
    uri = common.make_uri("library://artist/7", None, "artist")
    results = [dict2entry({"uri": uri, "title": "Kim Larsen", "media_type": MediaType.MUSIC,
                           "playback": PlaybackType.AUDIO, "match_confidence": 90,
                           "skill_id": common.NAME})]
    kept = matcher.filter_results(results, "kim larsen", "da-dk", MediaType.MUSIC, message=Message("x"))
    assert [r.uri for r in kept] == [uri]


def test_ovos_audio_picks_this_backend(monkeypatch):
    pytest.importorskip("ovos_audio")
    from ovos_audio.audio import AudioService
    from ovos_media_provider_ha_music import backend as backend_module
    bus = FakeBus()
    service = AudioService(bus, autoload=False, disable_ocp=True)
    ours = backend_module.HAMusicBackend({}, bus)
    played = []
    monkeypatch.setattr(ours, "play", lambda repeat=False: played.append(ours._now_playing))
    service.service = [ours]
    service.default = None
    uri = common.make_uri("library://artist/7", None, "artist")
    service.play([uri], None)
    assert len(played) == 1 and common.read_uri(played[0]) == common.read_uri(uri)


def test_play_reaches_providers_without_ocp_skills():
    pytest.importorskip("ocp_pipeline")
    from ocp_pipeline.opm import OCPPipelineMatcher
    from ovos_media_provider_ha_music.compat import providers_are_media_skills
    providers_are_media_skills()
    matcher = OCPPipelineMatcher(bus=FakeBus(), config={"legacy": True})
    matcher.skill_aliases.clear()
    matcher.media_providers = {"ha-music": object()}
    assert matcher.match_high(["play some jazz"], "en-US", Message("x")) is not None
    assert matcher.skill_aliases == {}
