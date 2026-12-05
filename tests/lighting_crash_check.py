"""Which one crashes: setting the quality, or a second lighting build in the same editor session?
   A: fresh editor, first build with quality=Preview.   B: fresh editor, two builds without quality."""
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


def fresh():
    for pid, _ in win32.processes('VNEditor.exe'): win32.kill(pid)
    time.sleep(4)
    call('editor_start'); call('editor_import_t3d', path=T3D, mode='new')


def build(label, quality=''):
    v, e = call('editor_build', what='lighting', wait_seconds=600, timeout_seconds=900, quality=quality)
    r = (v.get('result') or {}) if not e else {}
    print('%s: verdict %s, quality_set %s, exited %s, mappings %s' % (
        label, r.get('verdict') if not e else v, r.get('quality_set'), r.get('editor_exited'),
        (r.get('lightmass') or [''])[0][-40:]), flush=True)
    return r


fresh(); build('A first build, quality=Preview', 'Preview')
fresh(); build('B build 1, no quality'); build('B build 2, no quality')
call('editor_stop')
