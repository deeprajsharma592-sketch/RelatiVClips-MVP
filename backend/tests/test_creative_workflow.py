"""Exercise actual skill compilers without model calls or customer media."""
import json
from copy import deepcopy

import pytest

from backend.pipeline import th1
from backend.pipeline.creative_profile import revise_motion
from backend.pipeline.edit_skills import SKILLS, direct_skill
from backend.services.edit_access import sanitize_brief


@pytest.mark.parametrize("skill", SKILLS)
def test_reference_survives_skill_compilation_and_revision(skill):
    words = json.loads((th1.REF / "input.json").read_text())["words"]
    speech = [{"w": w["text"], "t0": w["start"], "t1": w["end"]} for w in words]
    brief = sanitize_brief({"prompt": "Explain this", "skill": skill, "creative": {
        "motion": "clock-iris", "sound": "off", "texture": "paper",
        "font": "editorial", "revisions": True,
    }})

    def fixture(_prompt):
        return (th1.REF / "example.json").read_text() if skill == "th1" else "{}"

    doc = direct_skill(skill, {"duration": 5, "meta": {}}, speech, brief, fixture)
    original = deepcopy(doc)
    settings = doc["meta"]["style_overrides"]
    cues = settings["library_cues"]
    assert cues and all(c["id"] == "clock-iris" and c["sound"] == "none" for c in cues)
    assert settings["creative"] == brief["creative"]
    proposal = deepcopy(doc)
    changed = proposal["meta"]["style_overrides"]
    changed[skill]["runs"] = []
    changed["library_cues"][0].update(id="idea-fold", color="#aa0022", text="replacement")
    revised = revise_motion(doc, proposal)["meta"]["style_overrides"]
    assert revised[skill] == settings[skill]
    assert revised["library_cues"][0] == dict(cues[0], id="idea-fold", color="#aa0022")
    assert doc == original
