"""Single-device private playground queue. Only outbound connections are needed."""
import asyncio
import json
import os
import signal
import sys
import tempfile
import time
from pathlib import Path

import asyncpg
import httpx
from dotenv import dotenv_values

import clip_storage as store

ROOT = Path(__file__).resolve().parent
PART = 3*1024**2
CONFIG = dotenv_values(Path.home()/'relativ server/.env')
DB = CONFIG['DATABASE_URL'].replace('+asyncpg','')
os.environ.update({k:v for k,v in CONFIG.items() if k.startswith('R2_') and v})
CFG = store._r2_config()
TESTERS = ['deeprajsharma592@gmail.com','siddharthc050505@gmail.com']


def key(row, name):
    return f"playground-v1/{row['id']}/{name}"


def parts(row):
    return range((row['bytes']+PART-1)//PART)


async def state(db,row,phase,detail):
    await db.execute('UPDATE playground_exports SET phase=$2,detail=$3,updated_at=now() WHERE id=$1',
                     row['id'],phase,detail)


class VoiceError(Exception):
    pass


class YieldToClips(Exception):
    pass


async def free_busy(db):
    return await db.fetchval("""SELECT EXISTS (SELECT 1 FROM public.tasks
            WHERE status IN ('queued','processing') AND worker_pool='free')""",timeout=6)


async def process(db,row):
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        tmp=Path(folder)
        (tmp/'spec.json').write_text(row['spec'])
        async with httpx.AsyncClient(timeout=90) as client:
            with (tmp/'source').open('wb') as out:
                for i in parts(row):
                    expected=min(PART,row['bytes']-PART*i)
                    async with client.stream('GET',store._presign_r2_object(key(row,i),'GET',120)) as r:
                        r.raise_for_status()
                        if int(r.headers['content-length'])!=expected:
                            raise ValueError('Part size mismatch')
                        async for buf in r.aiter_bytes():
                            out.write(buf)
            if await free_busy(db):
                raise YieldToClips()
            child=await asyncio.create_subprocess_exec(sys.executable,str(ROOT/'render.py'),
                    cwd=folder,stdout=asyncio.subprocess.PIPE,start_new_session=True,
                    env={k:v for k,v in os.environ.items() if k in ('HOME','PATH','LD_LIBRARY_PATH','HF_HUB_OFFLINE','OMP_NUM_THREADS','LANG')})
            try:
                async with asyncio.timeout(1800):
                    while True:
                        if time.time()>=int((ROOT/'deadline').read_text()) or await free_busy(db):
                            raise YieldToClips()
                        try:
                            line=await asyncio.wait_for(child.stdout.readline(),timeout=3)
                        except asyncio.TimeoutError:
                            continue
                        if not line:
                            break
                        note=line.decode(errors='ignore').strip()
                        if note in ('Generating HeyGen Free narration','Transcribing speech on GPU','Compositing and encoding H.264 on RTX 5050','Export verified'):
                            await state(db,row,'rendering',note)
                    status = await child.wait()
                    if status == 41:
                        raise VoiceError('OpenRouter privacy settings block HeyGen Free. No audio generated.')
                    if status == 42:
                        raise VoiceError('HeyGen Free narration unavailable. Retry later or use a voice recording.')
                    if status:
                        raise RuntimeError('Render failed')
            finally:
                if child.returncode is None:
                    os.killpg(child.pid,signal.SIGKILL)
                    await child.wait()
            path=tmp/'export.mp4'
            async def send():
                with path.open('rb') as f:
                    while buf:=f.read(1048576):
                        yield buf
            output=key(row,'export.mp4')
            await state(db,row,'rendering','Uploading verified MP4')
            response=await client.put(store._presign_r2_object(output,'PUT',1800),content=send(),
                    headers={'Content-Type':'video/mp4','Content-Length':str(path.stat().st_size)})
            response.raise_for_status()
            download=store._presign_r2_object(output,'GET',3600,'RelatiV-Edit.mp4')
            lines=json.loads((tmp/'timeline.json').read_text())['lines']
            await db.execute("""UPDATE playground_exports SET phase='done',detail='MP4 ready for one hour',
                    updated_at=now(),uploads=null,download=$2,transcript=$3 WHERE id=$1""",
                    row['id'],download,json.dumps(lines))


def purge(row,include_output):
    names=list(parts(row))+(['export.mp4'] if include_output else [])
    with httpx.Client(timeout=30) as client:
        return all(store._delete_r2_object(CFG,key(row,i),client=client) for i in names)


async def tick(db):
    await db.execute("""UPDATE playground_exports SET phase='failed',detail='Upload expired',updated_at=now()
        WHERE phase IN ('waiting','uploading') AND NOT submitted AND created_at<now()-interval '30 minutes'""")
    rows=await db.fetch("""SELECT p.* FROM playground_exports p JOIN auth.users u ON p.owner_id=u.id
        WHERE lower(u.email)=ANY($1::text[]) AND u.email_confirmed_at IS NOT NULL
        AND (phase='waiting' OR (phase='uploading' AND submitted) OR phase='rendering')
        ORDER BY created_at""",TESTERS)
    for row in rows:
        if row['phase']=='waiting':
            urls=[store._presign_r2_object(key(row,i),'PUT',1800) for i in parts(row)]
            await db.execute("""UPDATE playground_exports SET phase='uploading',detail='Ready for media',
                uploads=$2,updated_at=now() WHERE id=$1""",row['id'],json.dumps(urls))
            return True
    if rows:
        row=rows[0]
        if await free_busy(db):
            if row['detail']!='Waiting for free clips':
                await state(db,row,'rendering','Waiting for free clips')
            return False
        await state(db,row,'rendering','Reading private upload')
        try:
            await process(db,row)
        except VoiceError as exc:
            await state(db,row,'failed',str(exc))
        except YieldToClips:
            await state(db,row,'rendering','Waiting for free clips')
            return False
        except Exception as exc:
            print('Render failure',type(exc).__name__,flush=True)
            await state(db,row,'failed','Render failed. Check audio, duration and video format. Try a shorter MP4.')
        await asyncio.to_thread(purge,row,False)
        return True
    expired=await db.fetchrow("""SELECT * FROM playground_exports WHERE phase IN ('done','failed')
        AND updated_at<now()-interval '1 hour' ORDER BY updated_at LIMIT 1""")
    if expired and await asyncio.to_thread(purge,expired,True):
        await db.execute('DELETE FROM playground_exports WHERE id=$1',expired['id'])
    return False


async def main():
    if not CFG:
        raise RuntimeError('Storage unavailable')
    db=await asyncpg.connect(DB,statement_cache_size=0,timeout=25,command_timeout=30)
    try:
        if sys.argv[1:]==['install']:
            await db.execute((ROOT/'queue.sql').read_text())
            print('Private queue installed')
            return
        deadline=int((ROOT/'deadline').read_text())
        print('Private worker ready',flush=True)
        while time.time()<deadline:
            jobs=await db.fetchval("""SELECT EXISTS(SELECT 1 FROM playground_exports WHERE
                phase NOT IN ('done','failed') OR updated_at<now()-interval '1 hour')""")
            if not jobs or not await tick(db):
                await asyncio.sleep(5)
        await db.execute('REVOKE ALL ON public.playground_exports FROM authenticated')
        for row in await db.fetch('SELECT * FROM public.playground_exports'):
            if not await asyncio.to_thread(purge,row,True):
                raise RuntimeError('Cleanup incomplete')
        await db.execute("DROP TABLE public.playground_exports; NOTIFY pgrst, 'reload schema'")
        print('Temporary queue removed',flush=True)
    finally:
        await db.close()


if __name__=='__main__':
    try:
        asyncio.run(main())
    except Exception as exc:
        print('Queue unavailable',type(exc).__name__,flush=True)
        sys.exit(1)
