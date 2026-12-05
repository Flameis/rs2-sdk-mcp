"""Package saves with a big map loaded, followed at once by more editor work (the post-save garbage collection
crashed the editor when a command arrived during it). Hidden mode with the hider running in this process."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools, content_tools  # noqa
from rs2mcp import editor as ed, win32
MAP = os.environ.get('RS2MCP_TEST_BIGMAP') or sys.exit('set RS2MCP_TEST_BIGMAP to the path of a large .roe map')


def call(t, **a):
    t0 = time.time(); r = call_tool(t, a); txt = r['content'][0]['text']
    try: v = json.loads(txt)
    except Exception: v = txt
    keep = v if isinstance(v, str) else {k: v[k] for k in v if k in ('saved', 'imported', 'created', 'open', 'pasted_lines',
                                                                      'ready', 'idle', 'blank', 'seconds', 'title')}
    print('== %-18s %5.1fs %s %s' % (t, time.time() - t0, 'ERROR' if r['isError'] else '', json.dumps(keep)[:200]))
    alive = bool(ed.editor_pids())
    if not alive: print('!! EDITOR GONE'); sys.exit(1)
    return v


call('editor_start')
call('editor_load_map', path=MAP, timeout_seconds=900)
for rnd in range(2):
    pk = 'RS2McpBig%d' % rnd
    call('asset_import', file=r'C:\rs2probe\T_Probe.tga', package=pk, name='T_B')
    call('package_save', package=pk, file=r'C:\rs2probe\%s.upk' % pk, overwrite=True)
    if rnd == 0:
        call('editor_kismet', action='open'); call('editor_kismet', action='close')
    else:
        call('editor_screenshots', viewport_only=True, width=640, height=360, shots=[
            {'path': r'C:\rs2probe\cap2\big_%d.png' % i, 'camera': c, 'settle_seconds': 2}
            for i, c in enumerate(([0, 0, 60000, -16384, 0, 0], [-20000, -20000, 8000, -4000, 8192, 0]))])
call('editor_status')
print('EDITOR ALIVE AT END:', bool(ed.editor_pids()))
