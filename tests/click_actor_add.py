"""editor_click_viewport on a fresh hidden editor, then ACTOR ADD (which crashes a fresh editor without a click)."""
import json, os, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools, content_tools  # noqa
from rs2mcp import editor as ed, win32
MAP = os.environ.get('RS2MCP_TEST_MAP') or sys.exit('set RS2MCP_TEST_MAP to the path of a .roe map')


def call(t, **a):
    r = call_tool(t, a); txt = r['content'][0]['text']
    try: v = json.loads(txt)
    except Exception: v = txt
    return v, r['isError']


v, e = call('editor_start'); print('start:', {k: v[k] for k in ('ready', 'hidden', 'autosave')} if not e else v)
v, e = call('editor_load_map', path=MAP); print('load:', v['idle'].get('idle') if not e else v, v.get('load_errors') if not e else '')
p = ed.pid(); onscreen = []; stop = False
def watch():
    while not stop:
        for h in win32.top_windows(p):
            if win32.on_screen(h): onscreen.append(win32.text(h)[:40])
        time.sleep(0.02)
threading.Thread(target=watch, daemon=True).start()
v, e = call('editor_click_viewport'); print('click:', v)
v, e = call('editor_command', commands=['ACTOR ADD CLASS=DominantDirectionalLight'], wait_seconds=20)
print('actor add:', 'ERROR ' + str(v) if e else [l[-110:] for l in v[0]['lines']][:6], v[0].get('note', '') if not e else '')
time.sleep(2)
stop = True
alive = bool(ed.editor_pids()); print('editor alive:', alive)
if alive:
    v, e = call('object_list', class_name='DominantDirectionalLight'); print('lights:', v['total'], v['objects'][:2])
print('ON-SCREEN samples during click and ACTOR ADD: %d %s' % (len(onscreen), sorted(set(onscreen))))
