"""Game View via G posted to the viewport; engine SHOT/TILEDSHOT while hidden; second-process capture while this
process's hider runs. Expects the editor running with VNSP-Greenroom loaded (capture_test.py)."""
import glob, json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools  # noqa
from rs2mcp import env, editor as ed, win32
OUT = r'C:\rs2probe\cap'
CAM = [-1500, -1500, 900, -2500, 8192, 0]       # low and angled, so sprites and volumes are in view


def shot(name, **kw):
    r = call_tool('editor_screenshot', dict(path=OUT + '\\' + name, viewport_only=True, width=960, height=540, scale=1.0,
                                            inline=False, settle_seconds=3, **kw))
    v = json.loads(r['content'][0]['text']) if not r['isError'] else r['content'][0]['text']
    print('==', name, v if isinstance(v, str) else {k: v[k] for k in ('size', 'mean', 'stddev', 'blank')})


def post_key(vk):
    p = ed.pid(); vp = ed.viewport(p)
    win32.post(vp, win32.WM_KEYDOWN, vk, 0x00220001); time.sleep(0.15); win32.post(vp, win32.WM_KEYUP, vk, 0xC0220001)


if '--second' in sys.argv:
    shot('second_process_hider_on.png', camera=CAM); sys.exit(0)

shot('gv_before.png', camera=CAM)
# the viewport must be shown to take input; do it inside a capture session
from rs2mcp.tools.editor_tools import CaptureSession
with CaptureSession(ed.pid(), viewport_only=True, width=960, height=540):
    post_key(0x47); time.sleep(1.0)              # G
shot('gv_after_G.png')
with CaptureSession(ed.pid(), viewport_only=True, width=960, height=540):
    post_key(0x47); time.sleep(1.0)              # G again (back)
shot('gv_back.png')

# engine screenshot commands while hidden
sd = env.user('ScreenShots'); before = set(glob.glob(os.path.join(sd, '**', '*.*'), recursive=True))
for cmd in ('SHOT', 'TILEDSHOT 2 64'):
    call_tool('editor_command', {'commands': [cmd], 'wait_seconds': 15}); time.sleep(3)
    new = sorted(set(glob.glob(os.path.join(sd, '**', '*.*'), recursive=True)) - before)
    print('==', cmd, '-> new files:', [(f, os.path.getsize(f)) for f in new]); before |= set(new)

# second process while this process keeps the editor hidden with its hider running
call_tool('editor_visibility', {'action': 'hide'})
print('hider running here:', ed._state['hidden'], ed._hider['thread'].is_alive())
r = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '--second'], capture_output=True, text=True, timeout=300)
print(r.stdout.strip()[-300:], r.stderr.strip()[-300:])
on = [win32.text(h) for h in win32.top_windows(ed.pid()) if not win32.offscreen(h)]
print('on screen now:', on)
