"""All capture features with the editor hidden, an on-screen watcher sampling every 20 ms, and a batch from a second
process while this process's hider runs. Expects the editor running with a map loaded (e.g. VNSP-Greenroom)."""
import json, os, subprocess, sys, threading, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools  # noqa
from rs2mcp import editor as ed, win32
OUT = r'C:\rs2probe\cap2'
CAMS = [[0, 0, 60000, -16384, 0, 0], [-20000, -20000, 8000, -4000, 8192, 0], [20000, -20000, 8000, -4000, 24576, 0],
        [0, -10000, 2000, -500, 16384, 0]]


def call(t, **a):
    r = call_tool(t, a); v = r['content'][0]['text']
    try: v = json.loads(v)
    except Exception: pass
    return v, r['isError']


def batch(prefix, cams, **kw):
    v, err = call('editor_screenshots', viewport_only=True, width=960, height=540, scale=1.0, game_view=True, **kw,
                  shots=[{'path': '%s\\%s_%d.png' % (OUT, prefix, i), 'camera': c, 'settle_seconds': 3} for i, c in enumerate(cams)])
    if err: print('== batch', prefix, 'ERROR', v); return
    print('== batch %s: %ss, blank %s' % (prefix, v['seconds'], v['blank']))
    for s in v['shots']: print('     #%d %s mean %.1f sd %.1f blank %s low_detail %s %s' % (
        s['index'], s['size'], s['mean'], s['stddev'], s['blank'], s['low_detail'], 'retried' if s.get('retried') else ''))


if '--second' in sys.argv:
    batch('second', CAMS[:2]); sys.exit(0)

os.makedirs(OUT, exist_ok=True)
call('editor_visibility', action='hide')
p = ed.pid(); onscreen = []; stop = False
def watch():
    while not stop:
        for h in win32.top_windows(p):
            if win32.on_screen(h): onscreen.append((win32.text(h)[:40], win32.rect(h)))
        time.sleep(0.02)
threading.Thread(target=watch, daemon=True).start()

v, err = call('editor_screenshot', path=OUT + r'\full.png', scale=0.5, inline=False, settle_seconds=2)
print('== full', v if err else {k: v[k] for k in ('size', 'mean', 'stddev', 'blank', 'captured_while_hidden')})
v, err = call('editor_screenshot', path=OUT + r'\vp_gameview.png', camera=CAMS[0], viewport_only=True, width=1280, height=720,
              scale=1.0, game_view=True, inline=False, settle_seconds=3)
print('== viewport game view', v if err else {k: v[k] for k in ('size', 'mean', 'stddev', 'blank', 'low_detail')})
batch('main', CAMS)
r = subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '--second'], capture_output=True, text=True, timeout=300)
print(r.stdout.strip(), r.stderr.strip()[-300:])
stop = True; time.sleep(0.1)
print('ON-SCREEN SAMPLES (editor windows on the desktop):', len(onscreen), sorted(set(t for t, _ in onscreen)))
