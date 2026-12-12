"""Learning-loop tests with persisted SQLite data and real prompt adapters."""
import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from backend.database.models import (
    Base, UserModel, TaskModel, CreatorProfileModel, ClipModel, ClipFeedbackEventModel,
)
from backend.taste.context import build_context, load_context_for_task, prompt_profile


class AsyncSessionAdapter:
    """Run actual SQL through SQLite without requiring an async DB driver."""
    def __init__(self, engine): self.session = Session(engine, expire_on_commit=False)
    async def __aenter__(self): return self
    async def __aexit__(self, *args): self.session.close()
    async def execute(self, query): return self.session.execute(query)
    async def commit(self): self.session.commit()
    async def refresh(self, obj): self.session.refresh(obj)
    def add(self, obj): self.session.add(obj)


@pytest.fixture
def database(monkeypatch):
    import backend.database.session as database_session
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[UserModel.__table__, TaskModel.__table__,
        CreatorProfileModel.__table__, ClipModel.__table__, ClipFeedbackEventModel.__table__])
    with Session(engine) as session:
        for owner in ("a", "b"):
            session.add(UserModel(id=owner, email=owner+"@example.test", role="creator", feedback_consent=True))
            session.add(TaskModel(task_id="task-"+owner, user_id=owner, url="https://example.test/same-source", job_payload={"url":"original"}))
            session.add(CreatorProfileModel(user_id=owner, taste_onboarded=True, clip_style="storytelling" if owner=="a" else "educational"))
            session.add(ClipModel(clip_id="clip-"+owner, task_id="task-"+owner, start=0, end=40, duration_s=40))
        session.commit()
    monkeypatch.setenv("CREATOR_LEARNING_ENABLED", "true")
    monkeypatch.setattr(database_session, "async_session", lambda: AsyncSessionAdapter(engine))
    yield engine
    engine.dispose()


def load(task="task-a"):
    return asyncio.run(load_context_for_task(task))


def test_feedback_changes_next_context_and_reset_removes_it(database):
    from backend.feedback.service import record_feedback_event
    before = load()
    async def react():
        async with AsyncSessionAdapter(database) as session:
            user = (await session.execute(select(UserModel).where(UserModel.id=="a"))).scalar_one()
            await record_feedback_event(session, "clip-a", "dislike", user=user, reason_codes=["no_context"])
    asyncio.run(react())
    after = load()
    assert after['version'] != before['version']
    assert after['learned']['selection_concerns'] == {"no_context":1}
    assert load("task-b")['learned'] == {}
    with Session(database) as session:
        trace = session.get(TaskModel, "task-a").job_payload
        assert trace['url'] == 'original'
        assert trace['selection_context_trace']['version'] == after['version']
        assert 'explicit' not in trace['selection_context_trace']
        session.execute(delete(ClipFeedbackEventModel).where(ClipFeedbackEventModel.user_id=="a"))
        session.commit()
    assert load()['version'] == before['version']


def test_consent_checked_on_every_attempt(database):
    assert prompt_profile(load()) is not None
    with Session(database) as session:
        session.get(UserModel, 'a').feedback_consent = False
        session.commit()
    context = load()
    assert context['status'] == 'opted_out'
    assert context['explicit'] == context['learned'] == {}
    assert prompt_profile(context) is None


def event(kind, *, clip='c', reasons=(), user='a', creator='a'):
    return SimpleNamespace(clip_id=clip, event_type=kind, reason_codes=list(reasons), user_id=user,
        creator_id=creator, clip_features={'clip_length_bucket':'30-60s', 'creator_authenticated':True})


def test_reactions_are_state_not_click_counts():
    events = [event('dislike', reasons=['hook_bad'])]*5
    assert build_context('a', events=events)['learned']['selection_concerns']=={'hook_bad':1}
    events.append(event('undislike'))
    assert build_context('a', events=events)['learned']=={}
    events.extend([event('like'),event('unlike')])
    assert build_context('a', events=events)['learned']=={}


def test_render_defects_downloads_and_other_creators_do_not_train_selection():
    events=[event('dislike',reasons=['captions_bad','face_track_bad']),event('download',clip='d'),
            event('dislike',clip='e',reasons=['hook_bad'],user='b')]
    assert build_context('a',events=events)['learned']=={}


def test_forged_event_owner_cannot_cross_clip_ownership(database):
    with Session(database) as session:
        session.add(ClipFeedbackEventModel(id='forged',user_id='a',creator_id='a',clip_id='clip-b',
                    event_type='dislike',points=-2,reason_codes=['hook_bad']))
        session.commit()
    assert load()['learned']=={}


def test_absent_task_and_storage_failure_are_not_cold_start(database, monkeypatch):
    assert load('missing')['status']=='unavailable'
    import backend.database.session as database_session
    def broken(): raise RuntimeError('database offline')
    monkeypatch.setattr(database_session,'async_session',broken)
    assert load()['status']=='unavailable'


def test_disabled_does_not_read_storage(monkeypatch):
    monkeypatch.delenv('CREATOR_LEARNING_ENABLED',raising=False)
    assert load()['status']=='disabled'


def test_both_prompt_builders_receive_updated_learning():
    from backend.taste.icl import build_selection_prompt_v3
    from backend.taste.staged_selection import scout_candidates
    context=build_context('a',events=[event('dislike',reasons=['no_context'])])
    profile=prompt_profile(context)
    seen=[]
    scout_candidates([{'start':0,'end':30,'text':'An example with enough context.'}],
                     creator_profile=profile,generate=lambda p: seen.append(p) or '{"clips": []}')
    director=build_selection_prompt_v3([],{},creator_profile=profile)
    assert seen and 'no_context' in seen[0] and 'no_context' in director
    assert 'Explicit preferences take precedence' in director


def test_local_adapter_passes_same_context_to_worker(monkeypatch):
    from backend.routers.local_router import run_local_orchestrator
    import backend.pipeline.orchestrator as orchestrator
    context=build_context('a',events=[event('dislike',reasons=['hook_bad'])])
    seen={}
    def pipeline(**kwargs): seen.update(kwargs); return {'clips':[]}
    monkeypatch.setattr(orchestrator,'run_new_pipeline',pipeline)
    asyncio.run(run_local_orchestrator('task-a','fixture.mp4',lambda *a,**kw:None,selection_context=context))
    assert seen['selection_context'] == context


def test_unverified_historical_events_are_not_training_data():
    legacy=event('dislike', reasons=['hook_bad'])
    legacy.clip_features={}
    assert build_context('a',events=[legacy])['learned']=={}


@pytest.mark.parametrize('status', ['ready', 'opted_out', 'unavailable', 'cold_start'])
def test_youtube_worker_bypasses_shared_results_when_learning_enabled(monkeypatch, status):
    from unittest.mock import AsyncMock
    from backend.routers import youtube_router
    from backend.utils.task_store import task_store
    import backend.taste.context as context_module
    import backend.caching.service as cache_service
    import backend.database.session as db_session
    context=build_context('a',status=status)
    monkeypatch.setattr(context_module,'load_context_for_task',AsyncMock(return_value=context))
    read=AsyncMock(return_value={'clips':[{'clip_id':'foreign'}]})
    write=AsyncMock()
    monkeypatch.setattr(db_session,'_DB_AVAILABLE',False)
    monkeypatch.setattr(cache_service,'get_cached_video',read)
    monkeypatch.setattr(cache_service,'save_cached_video',write)
    selected=AsyncMock(return_value={'clips':[]})
    monkeypatch.setattr(youtube_router,'run_youtube_orchestrator',selected)
    monkeypatch.setattr(youtube_router,'PIPELINE_VERSION',2)
    task=task_store.create_task('https://youtu.be/dQw4w9WgXcQ',user_id='a',persist=False)
    asyncio.run(youtube_router.run_youtube_pipeline_async(task['task_id'],task['url'],lambda *a,**kw:None))
    read.assert_not_awaited()
    write.assert_not_awaited()
    if status == 'unavailable':
        selected.assert_not_awaited()
        assert task_store.get_task(task['task_id'])['status'] == 'failed'
    else:
        assert selected.await_args.kwargs['selection_context'] == context


def test_youtube_actual_selection_receives_creator_context(monkeypatch):
    monkeypatch.setenv("AUDIO_ENERGY_ENABLED", "false")
    from backend.routers import youtube_router
    from backend.pipeline.moment_detector import Moment
    import backend.signals as signals
    import backend.taste.staged_selection as selection
    monkeypatch.setattr(signals,'fetch_youtube_replay_signal',lambda _:None)
    seen=[]
    def scout(prompt): seen.append(prompt); return '{"clips": []}'
    def director(prompt, **kwargs): seen.append(prompt); return ('{"clips": [','mock')
    monkeypatch.setattr(selection,'scout_generate',scout)
    monkeypatch.setattr(selection,'director_generate',director)
    moments=[Moment(index=1,start=0,end=30,signal_type='density',score=.8,snippet='An example with enough words to make a complete story about learning from mistakes.')]
    context=build_context('a',events=[event('dislike',reasons=['no_context'])])
    with pytest.raises(RuntimeError,match='STORY_SELECTION_FAILED'):
        youtube_router._run_moment_pipeline(url='https://youtu.be/fixture',task_id='fixture',moments=moments,
            top_for_surgery=moments,prompt='unused',video_meta={'title':'fixture','duration_s':60},video_duration_s=60,
            callback=lambda *a,**kw:None,info={'duration_s':60,'transcript':{'segments':[{'start':0,'end':30,'text':moments[0].snippet}]}},
            selection_context=context)
    assert len(seen)>=2
    assert 'no_context' in seen[0] and 'no_context' in seen[1]


def test_local_personalization_cannot_silently_use_budget_fallback(monkeypatch):
    from backend.pipeline.orchestrator import _run_stage_6_taste_select
    from backend.llm import cost_control
    monkeypatch.setattr(cost_control,'should_smart_skip',lambda _: (True,'test'))
    monkeypatch.setattr(cost_control,'budget_exceeded',lambda:True)
    context=build_context('a',events=[event('dislike',reasons=['no_context'])])
    with pytest.raises(RuntimeError,match='budget exhausted'):
        _run_stage_6_taste_select([{'start':0,'end':30,'score':1}],None,None,{},None,selection_context=context)


def test_request_niche_overrides_saved_profile_without_mutating_it():
    profile=SimpleNamespace(taste_onboarded=True,niche='gaming')
    context=build_context('a',profile)
    assert prompt_profile(context,{'niche':'education'})['explicit_preferences']['niche']=='education'
    assert prompt_profile(context,{'niche':'general'})['explicit_preferences']['niche']=='gaming'
    assert context['explicit']['niche']=='gaming'
