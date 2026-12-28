"""Run a synthetic fixture through storage and the worker, then remove only this test."""
import asyncio
import json
import uuid
from pathlib import Path
import asyncpg
import httpx
import worker

async def smoke():
    db=await asyncpg.connect(worker.DB,statement_cache_size=0,timeout=30)
    if await worker.free_busy(db):
        print('Clips active, skipped')
        return
    media=Path('sample.mp4').read_bytes()
    spec=dict(style='th3',auto=True,format='9:16',band='Lower',calm=False)
    job=uuid.uuid4()
    row=await db.fetchrow("""INSERT INTO playground_exports(id,owner_id,bytes,spec,phase,submitted)
      SELECT $1,id,$2,$3,'rendering',true FROM auth.users WHERE lower(email)=$4
      RETURNING *""",job,len(media),json.dumps(spec),worker.TESTERS[0])
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            r=await client.put(worker.store._presign_r2_object(worker.key(row,0),'PUT',600),content=media)
            print('Fixture PUT',r.status_code,flush=True)
            if not r.is_success:
                return
            await worker.process(db,row)
            result=await db.fetchrow("SELECT phase,download,transcript FROM playground_exports WHERE id=$1",job)
            print(result['phase'],result['transcript'],flush=True)
            async with client.stream('GET',result['download'],headers={'Range':'bytes=0-99'}) as r:
                print('MP4 GET',r.status_code,r.headers.get('content-range'),flush=True)
    finally:
        if await asyncio.to_thread(worker.purge,row,True):
            await db.execute('DELETE FROM playground_exports WHERE id=$1',job)
        await db.close()

try:
    asyncio.run(smoke())
except Exception as exc:
    print(type(exc).__name__)
    raise SystemExit(1)
