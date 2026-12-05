"""Capture features with the editor hidden: full window, viewport-only at a fixed size, SHOW toggles, a batch, a
capture from a second process while this one's hider runs, and the engine's own SHOT/TILEDSHOT."""
import glob, json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools  # noqa
from rs2mcp import env
OUT = r'C:\rs2probe\cap'
os.makedirs(OUT, exist_ok=True)
MAP = env.game('SDKExtras', 'VNSP-Greenroom.roe')
CAM = [0, 0, 4000, -12000, 0, 0]


def call(t, **a):
    r = call_tool(t, a)
    txt = [c for c in r['content'] if c['type'] == 'text'][0]['text']
    try: v = json.loads(txt)
    except Exception: v = txt
    show = v if isinstance(v, str) else {k: v[k] for k in v if k not in ('lines', 'log', 'shots')}
    print('== %-18s %s %s' % (t, 'ERROR' if r['isError'] else '', json.dumps(show)[:300]))
    return v


if '--second' in sys.argv:                      # run as the second process
    call('editor_screenshot', path=OUT + r'\second_process.png', camera=CAM, settle_seconds=4, scale=0.5, inline=False)
    sys.exit(0)

call('editor_start')
call('editor_load_map', path=MAP)
call('editor_screenshot', path=OUT + r'\full.png', camera=CAM, settle_seconds=5, scale=0.5, inline=False)
call('editor_screenshot', path=OUT + r'\viewport_1280x720.png', viewport_only=True, width=1280, height=720, scale=1.0, inline=False)
call('editor_screenshot', path=OUT + r'\viewport_nosprites.png', viewport_only=True, width=1280, height=720, scale=1.0,
     show_toggles=['SPRITES', 'VOLUMES', 'PATHS'], inline=False)
b = call('editor_screenshots', viewport_only=True, width=960, height=540, scale=1.0, shots=[
    {'path': OUT + r'\batch_%d.png' % i, 'camera': [x, y, 3000, -9000, yaw, 0], 'settle_seconds': 3}
    for i, (x, y, yaw) in enumerate(((0, 0, 0), (2000, 0, 32768), (0, 2000, 16384)))])
for s in b.get('shots', []): print('   shot', s['index'], s['size'], 'mean', s['mean'], 'sd', s['stddev'], 'blank', s['blank'], s.get('retried', ''))

# second process while this process's hider runs (hidden mode on in this process)
from rs2mcp import editor as ed
print('hider running here:', ed._state['hidden'], bool(ed._hider['thread'] and ed._hider['thread'].is_alive()))
r = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '--second'], capture_output=True, text=True, timeout=300)
print(r.stdout.strip()[-400:], r.stderr.strip()[-300:])

# the engine's own screenshot commands, editor hidden
sd = env.user('ScreenShots')
before = set(glob.glob(os.path.join(sd, '**', '*.*'), recursive=True))
for cmd in ('SHOT', 'TILEDSHOT 2 64'):
    call('editor_command', commands=[cmd], wait_seconds=15)
    time.sleep(3)
    new = sorted(set(glob.glob(os.path.join(sd, '**', '*.*'), recursive=True)) - before)
    print('   %s -> new files: %s' % (cmd, [(os.path.basename(f), os.path.getsize(f)) for f in new]))
    before |= set(new)
call('editor_status')
