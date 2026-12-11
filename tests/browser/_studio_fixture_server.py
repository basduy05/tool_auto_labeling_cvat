"""Isolated login/presence/telemetry state; real app/models, demo datasets only. Local test port 5002."""
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
for name in ('KV_REST_API_URL','KV_REST_API_TOKEN','UPSTASH_REDIS_REST_URL','UPSTASH_REDIS_REST_TOKEN','ADMIN_KEY'):
    os.environ.pop(name,None)

from autocvat.services import landing_core as LC  # noqa: E402

LC.DATA=ROOT/'scratch'/'studio_integration_fixture_state'
LC.DATA.mkdir(parents=True,exist_ok=True)
LC.STORE=LC.FileStore()
state=LC._default_state()
state['users']=[{'id':'fixture-user','name':'Integration Reviewer','username':'studio-test',
                'hash':LC.hash_key(state,'fixture-pass-not-a-real-password'),'status':'approved',
                'role':'annotator','terms_accepted_at':'fixture'}]
LC.STORE.save(state)

if __name__=='__main__':
    import uvicorn
    from autocvat.api.app import app
    uvicorn.run(app,host='127.0.0.1',port=5002,log_level='warning')
