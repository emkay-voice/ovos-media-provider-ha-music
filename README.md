# <img src='https://raw.githubusercontent.com/emkay-voice/ovos-media-provider-ha-music/main/icon.png' card_color='#18BCF2' width='50' height='50' style='vertical-align:bottom'/> ovos-media-provider-ha-music

**Music Assistant through Home Assistant, for [OpenVoiceOS](https://openvoiceos.org).**
Say *"play Kim Larsen in the living room"*, and
[Music Assistant](https://www.music-assistant.io/) plays it on the living room
speaker. Made for [Emkay](https://emkay.ai), usable on any OVOS.

There is nothing to set up for it on the device: no Music Assistant address
and no token. It goes through the link to Home Assistant the device already
has, and Home Assistant's own Music Assistant integration does the talking.
That also makes it work where Music Assistant can't be reached directly, as in
Emkay in a browser (Music Assistant is usually `http://` on the local network,
which an `https://` page may not call).

## What it does

- **Searches Music Assistant** when OCP is asked to play something: artists,
  albums, tracks and playlists, radio, podcasts and audiobooks, from every
  provider Music Assistant has (your files, Spotify, Tidal, radio...).
- **Plays on a Music Assistant speaker**, and OCP's *pause*, *stop*,
  *next* and *previous* control that speaker.
- **Picks the speaker**:
  1. the room said at the end: *"... in the kitchen"*, *"... i stuen"*, *"... on the Sonos"*.
     The rooms are Home Assistant's areas, with their aliases, and the speakers' own names;
  2. otherwise the speaker in the room the device is in (its area in Home Assistant). With
     [Emkay Home](https://github.com/emkay-voice/emkay-home), that is the room of the Emkay
     that was asked;
  3. otherwise the speaker chosen in the control panel;
  4. otherwise the only speaker there is.
- **Turns the speaker down** while the device listens or speaks, when the
  speaker is in the same room.

It understands the rooms in Emkay's fourteen languages: English, Danish, German,
Spanish, French, Italian, Dutch, Portuguese (Brazil and Portugal), Catalan,
Galician, Basque, Swedish and Norwegian Bokmål.

## What it needs

- Home Assistant with the
  [Music Assistant integration](https://www.home-assistant.io/integrations/music_assistant/).
- The device linked to Home Assistant:
  - an OVOS device, or Emkay Home: [ovos-phal-plugin-ha-link](https://github.com/emkay-voice/ovos-phal-plugin-ha-link) 0.1.0 or newer;
  - Emkay: "Connect to my Home Assistant" (it comes with Emkay).

Until both are there, the provider finds nothing and stays out of the way.

## Install

```bash
pip install ovos-media-provider-ha-music
```

It comes with Emkay and Emkay Home.

## The control panel

Under *Music*, the page *Music Assistant* shows whether Home Assistant is
connected and Music Assistant found, the speakers and their rooms, and the
room of the device itself. Its settings, in `media_providers.ha-music`:

| Setting | Default | |
|---|---|---|
| `speaker` | none | the speaker used when no room is said and the device's room has none |
| `follow_room` | `true` | play in the room the device is in |
| `duck` | `true` | turn the speaker down while the device listens or speaks, in the same room |
| `radio_mode` | `false` | Music Assistant's radio mode: similar music follows when the song, album or artist ends |
| `enabled` | `true` | the provider itself (the panel's on/off) |

## How it works

Four entry points in one package:

| Entry point | What it is |
|---|---|
| `opm.media.provider` `ha-music` | the search: OCP's pipeline asks it in-process |
| `opm.ocp.extractor` | tells OCP that a result's uri can be played here |
| `mycroft.plugin.audioservice` | the player, for ovos-audio: a remote backend, nothing plays on the device |
| `opm.media.audio` `ovos-media-audio-plugin-ha-music` | the same player for ovos-media (ovos-plugin-manager 3) |

ovos-media does not load a remote player by itself, so it needs an entry in
`media`:

```json
"audio_players": {"ha-music": {"module": "ovos-media-audio-plugin-ha-music"}}
```

A result's uri is `ha-music////:<Music Assistant's uri>/<speaker or auto>/<kind>`.
The four slashes get it through OCP's result filter in
ovos-ocp-pipeline-plugin 1.5, which checks the extractors it finds as
`<id>////`; a fixed filter takes it too.

The provider and the player talk to the link with `ovos.ha.music.*` bus
messages (see ovos-phal-plugin-ha-link's README). They only reach Music
Assistant's speakers: they are not a way to call any action in Home Assistant.

Until OCP has
[OpenVoiceOS/ovos-ocp-pipeline-plugin#193](https://github.com/OpenVoiceOS/ovos-ocp-pipeline-plugin/pull/193),
OCP does not match "play ..." at all when only MediaProviders are installed
and no old OCP search skill. `compat.py` lets the providers count, for as long
as OCP needs it.

Where no ovos-audio runs (Emkay Home: the OVOS in the house plays nothing
itself), `HAMusicPlayer.listen_audio_service()` takes OCP's
`mycroft.audio.service.*` messages for these uris instead.

## Questions and ideas

Ask, share an idea or show what you made in [Emkay's discussions](https://github.com/orgs/emkay-voice/discussions) – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-media-provider-ha-music/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.

The Music Assistant logo belongs to the Music Assistant project. It is shown only to say what this plugin works with, taken from [Home Assistant's brands](https://github.com/home-assistant/brands); this plugin is not made or endorsed by them.
