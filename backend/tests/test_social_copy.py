import json

from backend.llm.claude_client import _build_viral_prompt, _parse_claude_response
from backend.taste.icl import build_selection_prompt_v3, parse_moment_response
from backend.utils.social_copy import social_copy
from backend.utils.task_store import TaskStore


def test_selection_returns_separate_post_copy_and_preserves_hook():
    prompt = build_selection_prompt_v3([{"start": 0, "end": 34, "snippet": "Room tone smooths cuts."}], {})
    assert '"description"' in prompt and '"hashtags": [' in prompt
    pick = {"moment_index": 1, "title": "Fix abrupt cuts", "caption": "HEAR THE DIFFERENCE",
            "description": "Room tone makes dialogue edits sound natural.",
            "hashtags": ["#RoomTone", "AudioEditing", "#roomtone", "#viral", "#Podcast"]}
    selected = parse_moment_response(json.dumps({"picks": [pick]}))[0]
    row = TaskStore._build_clip_rows("project", [{**selected, "clip_id": "clip"}])[0]
    assert row["description"] == pick["description"]
    assert row["caption"] == pick["caption"]
    assert row["hashtags"] == "#RoomTone #AudioEditing #Podcast"


def test_local_clip_prompt_and_legacy_tags():
    assert '"description"' in _build_viral_prompt({}, {}, [])
    clip = _parse_claude_response(json.dumps({"clips": [
        {"description": "A short  explanation. #Coffee", "hashtags": "#Coffee, #Espresso #कॉफ़ी"}
    ]}))[0]
    assert clip == {"description": "A short explanation.", "hashtags": "#Coffee #Espresso #कॉफ़ी"}


def test_malformed_metadata_does_not_break_selection():
    assert social_copy({"description": {}, "hashtags": [None, {}, "#", "#Reels"]}) == {
        "description": "", "hashtags": "",
    }
    assert social_copy({"hashtags": ["A", "B", "C", "D", "E", "F"]})["hashtags"] == "#A #B #C #D #E"
