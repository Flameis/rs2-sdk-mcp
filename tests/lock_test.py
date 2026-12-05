"""Editor lease across processes.
   python tests/lock_test.py            runs the whole scenario (spawns the holder process itself)
   python tests/lock_test.py --holder   (internal) starts the editor, holds it, stops it when told"""
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools  # noqa
from rs2mcp import editor as ed, lock, win32
FLAG = os.path.join(HERE, 'work', 't', 'lock_test_stop')


def call(t, **a):
    r = call_tool(t, a); txt = r['content'][0]['text']
    try: return json.loads(txt), r['isError']
    except Exception: return txt, r['isError']


if '--holder' in sys.argv:
    os.environ['RS2MCP_OWNER'] = 'lock_test holder'
    v, e = call('editor_start'); print('holder: started', v.get('pid') if not e else v, flush=True)
    while not os.path.exists(FLAG): time.sleep(1); call('editor_command', commands=['GAMEVER'], wait_seconds=5)
    mode = open(FLAG).read().strip()
    if mode == 'stop':
        v, e = call('editor_stop'); print('holder: stopped', v if e else v.get('forced'), flush=True)
    else:
        print('holder: exiting without stopping (simulated crash of the owner)', flush=True)
        os._exit(0)
    sys.exit(0)

os.environ['RS2MCP_OWNER'] = 'lock_test other'
for pid, _ in win32.processes('VNEditor.exe'): win32.kill(pid)
lock.release(force=True)
if os.path.exists(FLAG): os.remove(FLAG)
h = subprocess.Popen([sys.executable, '-I', os.path.abspath(__file__), '--holder'], stdout=subprocess.PIPE, text=True)
print(h.stdout.readline().strip())                                   # holder started the editor

v, e = call('editor_command', commands=['GAMEVER']); print('1 other drives (expect refusal):', 'REFUSED' if e else 'ALLOWED', '|', str(v)[:150])
v, e = call('editor_screenshot', inline=False); print('2 other screenshot (expect refusal):', 'REFUSED' if e else 'ALLOWED')
v, e = call('editor_stop'); print('3 other stops (expect refusal):', 'REFUSED' if e else 'ALLOWED')
v, e = call('editor_status'); print('4 status (read-only, allowed):', 'OK' if not e else v, '| lock:', v.get('lock') if not e else '')
v, e = call('editor_dialogs'); print('5 dialogs (read-only, allowed):', 'OK' if not e else v)

open(FLAG, 'w').write('crash'); h.wait(30); print(h.stdout.read().strip())
v, e = call('editor_lock'); print('6 after owner died, lock:', v)
v, e = call('editor_command', commands=['GAMEVER']); print('7 other drives now (expect allowed):', 'REFUSED ' + str(v)[:120] if e else 'ALLOWED')
v, e = call('editor_lock'); print('8 lock now:', {k: v.get(k) for k in ('held', 'mine', 'owner')})
v, e = call('editor_stop'); print('9 other stops:', v if e else ('forced', v.get('forced')))
v, e = call('editor_lock'); print('10 lock after stop:', v)
os.remove(FLAG)
