import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.llm.claude_client import _build_viral_prompt, _parse_claude_response
from backend.routers.socials_router import GenerateClipCopyRequest, generate_clip_social_copy
from backend.taste.icl import build_selection_prompt_v3, parse_moment_response
from backend.utils.social_copy import ensure_clips_social_copy, social_copy
from backend.utils.task_store import TaskStore


def test_selection_returns_separate_post_copy_and_preserves_hook():
    prompt = build_selection_prompt_v3([{"start": 0, "end": 34, "snippet": "Room tone smooths cuts."}], {})
    assert '"description"' in prompt and '"hashtags": [' in prompt
    assert "EVERY pick" in prompt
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


def test_clean_clip_title_and_auto_upload_description_merge():
    from backend.utils.social_copy import (
        clean_clip_title,
        ensure_clips_social_copy,
        merge_caption_and_hashtags,
    )

    repaired = clean_clip_title(
        "significant. Okay, here we go, boys. Her",
        description="Why discipline beats short-term motivation in daily habits.",
        hook="Okay, here we go, boys.",
    )
    assert repaired == "Why Discipline Beats Short-Term Motivation in Daily Habits"
    assert clean_clip_title("Title a") == "Title a"

    clips = [
        {
            "viral_title": "significant. Okay, here we go, boys. Her",
            "caption": "Listen carefully to what changed.",
            "snapped_text": "Most people quit early because they rely on hype instead of systems.",
        }
    ]
    ensure_clips_social_copy(clips)
    assert not clips[0]["viral_title"].startswith("significant")
    assert clips[0]["description"]
    assert "#" in clips[0]["hashtags"]

    merged = merge_caption_and_hashtags("Daily systems #Systems build lasting habits.", "#Systems #Habits")
    assert merged == "Daily systems #Systems build lasting habits.\n\n#Habits"


def test_ensure_clips_social_copy_fills_every_missing_clip_via_llm():
    calls = []

    def fake_llm(prompt: str) -> str:
        calls.append(prompt)
        return json.dumps({
            "clips": [
                {
                    "index": 1,
                    "viral_title": "MIGHTY MOUSE ON PEREIRA",
                    "description": "Demetrious Johnson breaks down why Alex Pereira's calf kick timing changes UFC title fights.",
                    "hashtags": ["#AlexPereira", "#DemetriousJohnson", "#UFC", "#MMA", "#FightBreakdown"],
                }
            ]
        })

    clips = [
        {
            "viral_title": "FIRST CLIP",
            "description": "Existing crisp description for clip one.",
            "hashtags": "#Podcast #Audio",
            "snapped_text": "First clip transcript.",
        },
        {
            "viral_title": "significant. Okay, here we go, boys. Her",  # 40-char snippet fallback
            "description": "",
            "hashtags": "",
            "snapped_text": "Significant moment breaking down Pereira's striking timing.",
        },
    ]

    result = ensure_clips_social_copy(clips, video_meta={"title": "Fight Breakdown"}, llm_callable=fake_llm)
    assert len(calls) == 1
    assert result[0]["description"] == "Existing crisp description for clip one."
    assert result[1]["description"].startswith("Demetrious Johnson breaks down")
    assert "#AlexPereira" in result[1]["hashtags"]
    assert result[1]["viral_title"] == "Mighty Mouse on Pereira"


def test_ensure_clips_social_copy_falls_back_when_llm_unavailable():
    clips = [
        {
            "viral_title": "TOP MOMENT",
            "description": "",
            "hashtags": "",
            "snapped_text": "Alex Pereira uses subtle stance shifts to mask his left hook against elite strikers.",
        }
    ]
    result = ensure_clips_social_copy(clips, video_meta={"title": "MMA Breakdown"}, llm_callable=None)
    assert result[0]["description"]
    assert "#" in result[0]["hashtags"]


@pytest.mark.asyncio
async def test_generate_clip_social_copy_endpoint_persists_missing_copy(monkeypatch):
    fake_clip = SimpleNamespace(
        clip_id="clip-1",
        task_id="task-1",
        viral_title="significant. Okay, here we go, boys. Her",
        caption="SIGNIFICANT. OKAY, HERE WE GO",
        description="",
        hashtags="",
        caption_words=[{"w": "Pereira"}, {"w": "sets"}, {"w": "up"}, {"w": "the"}, {"w": "kick."}],
    )
    fake_task = SimpleNamespace(task_id="task-1", url="https://youtube.com/watch?v=abc")
    fake_session = AsyncMock()

    async def fake_execute(stmt):
        text_sql = str(stmt)
        res = SimpleNamespace()
        if "FROM clips" in text_sql:
            res.scalar_one_or_none = lambda: fake_clip
        else:
            res.scalar_one_or_none = lambda: fake_task
        return res

    fake_session.execute = fake_execute

    monkeypatch.setattr(
        "backend.taste.staged_selection.director_generate",
        lambda prompt: (
            json.dumps({
                "clips": [{
                    "index": 0,
                    "viral_title": "PEREIRA KICK SETUP",
                    "description": "Breakdown of how Alex Pereira masks low kicks inside the pocket.",
                    "hashtags": ["#AlexPereira", "#UFC", "#MMA", "#Striking"],
                }]
            }),
            "mock",
        ),
    )

    out = await generate_clip_social_copy(
        "clip-1",
        req=GenerateClipCopyRequest(force=False),
        user=SimpleNamespace(id="u1"),
        session=fake_session,
    )
    assert out["success"] is True
    assert out["description"] == "Breakdown of how Alex Pereira masks low kicks inside the pocket."
    assert out["hashtags"] == "#AlexPereira #UFC #MMA #Striking"
    assert fake_clip.description == out["description"]
    assert fake_clip.hashtags == out["hashtags"]
    assert fake_session.commit.await_count == 1


def test_replaces_leaked_internal_review_and_anchors_channel_and_guest_entities():
    from backend.utils.social_copy import (
        extract_source_entities,
        looks_like_internal_review,
        missing_source_context,
    )

    leaked = (
        "Guest recounts a childhood nightmare about a scary figure, then declines to lock the money "
        "and keeps playing. The payoff depends on a noisy transcript and a loosely linked game decision."
    )
    assert looks_like_internal_review(leaked) is True

    meta = {
        "title": "Lock Or Open With Samay Raina | Ashish Chanchlani",
        "channel": "ashish chanchlani vines",
    }
    entities = extract_source_entities(meta)
    assert "Ashish Chanchlani" in entities
    assert "Samay Raina" in entities

    clip = {
        "viral_title": "Childhood Nightmare Ends In Bold Refusal",
        "description": leaked,
        "hashtags": "#GameShow #ChildhoodNightmare #HindiPodcast #LockOrOpen #CelebrityConfession",
        "snapped_text": "Maine bachpan mein ek bhoot dekha tha phir bhi game nahi chhoda.",
    }
    assert missing_source_context(clip, meta) is True

    prompts = []

    def fake_llm(prompt: str) -> str:
        prompts.append(prompt)
        return json.dumps({
            "clips": [{
                "index": 0,
                "viral_title": "Ashish Chanchlani & Samay Raina's Wild Childhood Nightmare",
                "description": "On Ashish Chanchlani's show, Samay Raina shares a creepy childhood nightmare before making a bold Lock or Open move.",
                "hashtags": ["#AshishChanchlani", "#SamayRaina", "#LockOrOpen", "#IndianComedy"],
            }]
        })

    result = ensure_clips_social_copy([clip], video_meta=meta, llm_callable=fake_llm)
    assert len(prompts) == 1
    assert "CHANNEL: ashish chanchlani vines" in prompts[0]
    assert "Ashish Chanchlani" in prompts[0]
    assert "Ashish Chanchlani" in result[0]["viral_title"]
    assert "noisy transcript" not in result[0]["description"]
    assert "#AshishChanchlani" in result[0]["hashtags"]


def test_reaction_video_prioritizes_main_matchup_in_prompt_and_fallback():
    from backend.utils.social_copy import extract_source_entities

    meta = {
        "title": "Joe Rogan REACTS To Alex Pereira vs Sergei Pavlovich",
        "channel": "JRE Clips",
    }
    entities = extract_source_entities(meta)
    assert entities[0] == "Alex Pereira vs Sergei Pavlovich"
    assert "Alex Pereira" in entities
    assert "Sergei Pavlovich" in entities

    prompt = build_selection_prompt_v3(
        [{"start": 0, "end": 40, "snippet": "That left hook changed the entire fight."}],
        meta,
    )
    assert "CHANNEL: JRE Clips" in prompt
    assert "KEY_ENTITIES: Alex Pereira vs Sergei Pavlovich" in prompt
    assert "Pereira vs Pavlovich" in prompt

    # Offline fallback (no LLM) must still carry matchup/entity hashtags and avoid generic-only tags
    clip = {
        "viral_title": "Unbelievable Power Shot Breakdown",
        "description": "The payoff depends on a noisy transcript.",
        "hashtags": "#MMA #Fight",
        "snapped_text": "That left hook changed the entire fight in round one.",
    }
    result = ensure_clips_social_copy([clip], video_meta=meta, llm_callable=None)
    assert "noisy transcript" not in result[0]["description"]
    assert "Alex Pereira vs Sergei Pavlovich" in result[0]["description"]
    assert "#AlexPereiraVsSergeiPavlovich" in result[0]["hashtags"] or "#AlexPereira" in result[0]["hashtags"]


def test_resolve_youtube_video_meta_falls_back_to_oembed(monkeypatch):
    from backend.services import monid_client

    monkeypatch.setattr(monid_client, "monid_enabled", lambda: False)
    monkeypatch.setattr(
        monid_client,
        "fetch_youtube_oembed_metadata",
        lambda video: {
            "title": "Lock Or Open | Ashish Chanchlani",
            "channel": "ashish chanchlani vines",
            "source": "oembed",
        },
    )
    resolved = monid_client.resolve_youtube_video_meta("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert resolved["title"] == "Lock Or Open | Ashish Chanchlani"
    assert resolved["channel"] == "ashish chanchlani vines"
