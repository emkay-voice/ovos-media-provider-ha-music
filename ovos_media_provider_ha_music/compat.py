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
"""Until OCP has OpenVoiceOS/ovos-ocp-pipeline-plugin#193.

ovos-ocp-pipeline-plugin 1.5's match_high gives up when no OCP search skill
has registered its aliases, even with MediaProviders loaded - so on an OVOS
whose music comes from providers only, "play ..." never reaches this
provider (or any other). The provider is loaded by OCP itself, in its own
process, so it can let the providers count as a media skill for the length of
match_high. It does nothing once OCP has the fix, and nothing where OCP is not
loaded.
"""
import inspect

KEY = "media_providers"


def providers_are_media_skills() -> bool:
    """Patch OCP's match_high if it needs it; True when patched."""
    try:
        from ocp_pipeline.opm import OCPPipelineMatcher
    except ImportError:
        return False
    original = OCPPipelineMatcher.match_high
    if getattr(original, "_providers_count", False):
        return True
    try:
        if "media_providers" in inspect.getsource(original):
            return False      # OCP has the fix
    except (OSError, TypeError):
        return False

    def match_high(self, utterances, lang, message=None):
        if self.skill_aliases or not getattr(self, "media_providers", None):
            return original(self, utterances, lang, message)
        self.skill_aliases[KEY] = []
        try:
            return original(self, utterances, lang, message)
        finally:
            self.skill_aliases.pop(KEY, None)

    match_high._providers_count = True
    OCPPipelineMatcher.match_high = match_high
    return True
