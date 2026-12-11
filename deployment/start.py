"""Run the packaged PAL5 web server with password protection on a cloud machine."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import sys
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--reset-password',action='store_true')
    args=parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Invalid port')
    os.chdir(ROOT)
    if sys.version_info[:2] not in ((3,12),(3,13)):
        parser.error('Use Python 3.12: bash deployment/install.sh, then .venv312/bin/python deployment/start.py')
    missing=[name for name in ('uvicorn','torch','torchvision','ultralytics','fastapi','scipy')
             if importlib.util.find_spec(name) is None]
    if missing:
        parser.error('Missing dependencies: '+', '.join(missing)+
                     '. Run bash deployment/install.sh successfully before starting the web server.')
    credentials=ROOT/'data/local/deployment/judge_access.json'
    password=os.environ.get('ACE_WEB_PASSWORD')
    if password or args.reset_password or not credentials.is_file():
        username=os.environ.get('ACE_WEB_USERNAME','judge')
        if not password:
            password=getpass.getpass('Choose a password for the judges (at least 12 characters): ')
            if password != getpass.getpass('Repeat password: '):
                parser.error('Passwords differ')
        if len(password)<12:
            parser.error('Use at least 12 characters')
        saved={'username':username,'password_sha256':hashlib.sha256(password.encode()).hexdigest()}
        credentials.parent.mkdir(parents=True,exist_ok=True)
        credentials.write_text(json.dumps(saved),encoding='utf-8')
        credentials.chmod(0o600)
    else:
        saved=json.loads(credentials.read_text(encoding='utf-8'))
    del password
    from deployment.ace_auth import JudgeAccess
    import uvicorn
    from server import app
    print(f'PAL5: http://localhost:{args.port}/m31/ace/app | username: {saved["username"]}',flush=True)
    print('Forward only this port. Password protects the page and all APIs. No automatic CVAT writes.',flush=True)
    uvicorn.run(JudgeAccess(app,**saved),host='0.0.0.0',port=args.port,workers=1,
                proxy_headers=True,forwarded_allow_ips='*')


if __name__=='__main__':
    main()
