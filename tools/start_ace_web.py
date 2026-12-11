"""Launch ACE Studio on localhost:5001, separate from the extension's server.

    python tools/start_ace_web.py
    python tools/start_ace_web.py --daemon
"""
import argparse
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=5001)
    parser.add_argument('--daemon',action='store_true')
    parser.add_argument('--restart',action='store_true')
    args=parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Port must be in 1..65535')
    root=Path(__file__).resolve().parents[1]
    command=[sys.executable,str(root/'server.py'),'--host','127.0.0.1','--port',str(args.port)]
    if args.daemon:command.append('--daemon')
    if args.restart:command.append('--restart')
    print(f'ACE Studio: http://127.0.0.1:{args.port}/m31/ace/app',flush=True)
    print('Upload -> review and save drafts -> confirm -> CVAT. No automatic CVAT writes.',flush=True)
    return subprocess.call(command,cwd=root)


if __name__=='__main__':
    raise SystemExit(main())
