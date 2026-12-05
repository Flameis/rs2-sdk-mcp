"""Lighting job on a hidden editor with a 4 KB terrain probe; then a second build picking a quality."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools, commandlet_tools  # noqa
from rs2mcp import editor as ed, win32
T3D = os.environ.get('RS2MCP_TEST_TERRAIN_T3D') or sys.exit('set RS2MCP_TEST_TERRAIN_T3D to a terrain .t3d file')


def call(t, **a):
    r = call_tool(t, a); txt = r['content'][0]['text']
    try: return json.loads(txt), r['isError']
    except Exception: return txt, r['isError']


def build(quality=''):
    t0 = time.time()
    v, e = call('editor_build', what='lighting', wait_seconds=600, timeout_seconds=1200, quality=quality)
    if e: print('ERROR', v); return None
    r = v.get('result') or {}
    print('== lighting%s: status %s in %.0fs | verdict %s | lightmass %s | critical %s | exited %s | quality_set %s' % (
        ' quality=' + quality if quality else '', v['status'], time.time() - t0, r.get('verdict'), r.get('lightmass'),
        r.get('critical'), r.get('editor_exited'), r.get('quality_set')))
    visible = [win32.text(h) for h in win32.top_windows(ed.pid()) if win32.on_screen(h)] if ed.editor_pids() else 'editor gone'
    print('   visible windows after: %s' % visible)
    return r


v, e = call('editor_start'); print('start', v.get('ready'), v.get('hidden'))
v, e = call('editor_import_t3d', path=T3D, mode='new'); print('import idle', v['idle'].get('idle') if not e else v)
r = build()
if r and r.get('options_controls'):
    print('   options dialog controls:')
    for c in r['options_controls']: print('     ', c)
    combos = [c for c in r['options_controls'] if c.get('entries')]
    pick = next((x for c in combos for x in c['entries'] if 'preview' in x.lower()), combos[0]['entries'][0] if combos else '')
    if pick: build(pick)
