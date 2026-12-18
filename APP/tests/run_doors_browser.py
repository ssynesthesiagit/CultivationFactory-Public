#!/usr/bin/env python3
"""DOORS_BROWSER=1: lead runs outside sandbox; isolated server, data and PIDs."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

APP=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--shots',type=Path,default=Path('/var/tmp/auto-audit/fix/SOL195-browser'))
    parser.add_argument('--serve',type=Path)
    parser.add_argument('--socket-fd',type=int)
    args=parser.parse_args()
    from tests.run_controller_browser import reserve_socket, seed_sheets, serve
    if args.serve:
        serve(args.serve,args.socket_fd); return 0
    if os.environ.get('DOORS_BROWSER')!='1':
        print('SKIP: lead must run DOORS_BROWSER=1 outside the sandbox'); return 0
    args.shots.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='sol195-browser-',dir='/var/tmp') as temporary:
        scratch=Path(temporary); data=scratch/'data'; seed_sheets(data)
        script=APP/'tests/doors.browser.test.mjs'
        env=dict(os.environ,PYTHONPATH=str(APP),PYTHONDONTWRITEBYTECODE='1',
                 TIANXIA_FOUNDRY_DATA=str(data),TIANXIA_FOUNDRY_SECURITY_DIR=str(data/'security'),
                 FACTORY_SEAT_PROVIDERS=str(data/'providers.json'))
        for key in ('TIANXIA_FACTORY_ZIP','TIANXIA_FACTORY_FIXTURE'): env.pop(key,None)
        with reserve_socket() as sock, (args.shots/'server.log').open('w') as log:
            base=f'http://127.0.0.1:{sock.getsockname()[1]}'
            process=subprocess.Popen([sys.executable,__file__,'--serve',str(data),'--socket-fd',str(sock.fileno())],
                cwd=APP,env=env,pass_fds=(sock.fileno(),),stdout=log,stderr=subprocess.STDOUT)
            print(f'Isolated server PID: {process.pid}',flush=True)
            try:
                sock.close(); deadline=time.monotonic()+120
                while True:
                    if process.poll() is not None: raise RuntimeError('Isolated server exited')
                    try:
                        with urllib.request.urlopen(base+'/api/session',timeout=2): break
                    except OSError:
                        if time.monotonic()>deadline: raise RuntimeError('Readiness timed out')
                        time.sleep(.2)
                result=subprocess.run(['node',str(script),base,str(args.shots)],cwd=APP,env=env,
                    capture_output=True,text=True,timeout=180)
                (args.shots/'browser.log').write_text(result.stdout+result.stderr)
                print(result.stdout+result.stderr); return result.returncode
            finally:
                if process.poll() is None:
                    process.terminate()
                    try: process.wait(timeout=15)
                    except subprocess.TimeoutExpired: process.kill(); process.wait()

if __name__=='__main__':
    sys.path.insert(0,str(APP))
    raise SystemExit(main())
