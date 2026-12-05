"""OBJ LOAD with PACKAGE= and a quoted FILE=, PNG import, Blender FBX import (live editor)."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools, content_tools  # noqa
P = r'C:\rs2probe'


def call(t, **a):
    r = call_tool(t, a); txt = r['content'][0]['text']
    try: return json.loads(txt), r['isError']
    except Exception: return txt, r['isError']


def lines(r): return [l for c in r for l in c.get('lines', []) if 'FLUSHLOG' not in l]


# 1. OBJ LOAD with PACKAGE= and quoted FILE= (the form reimport scripts use)
r, _ = call('editor_command', commands=['OBJ LOAD PACKAGE=RS2McpProbe FILE="%s\\RS2McpProbe.upk"' % P,
                                        'OBJ LIST PACKAGE=RS2McpProbe'], wait_seconds=20)
print('== OBJ LOAD'); print('\n'.join(l[:160] for l in lines(r)[:30]))
# a stock package by full path, quoted path with spaces
from rs2mcp import env
sb = env.game('ROGame', 'BrewedPC', 'Packages', 'StaticMeshes', 'ENV_VN_US_Sandbags.upk')
r, _ = call('editor_command', commands=['OBJ LOAD PACKAGE=ENV_VN_US_Sandbags FILE="%s"' % sb, 'OBJ LIST PACKAGE=ENV_VN_US_Sandbags'], wait_seconds=20)
print('== OBJ LOAD stock'); print('\n'.join(l[:160] for l in lines(r)[:20]))

# 2. PNG and 3. FBX
for f, n in ((P + r'\T_Png.png', 'T_Png'), (P + r'\fbx\cube_static.fbx', 'SM_FbxCube'), (P + r'\fbx\cube_skinned.fbx', 'SK_FbxCube')):
    r, err = call('asset_import', file=f, package='RS2McpLive', group='G', name=n)
    print('== import', n, 'error' if err else '', r if isinstance(r, str) else {k: r[k] for k in ('imported', 'factory', 'log')})
r, _ = call('object_list', package='RS2McpLive'); print('== list', r['objects'] if isinstance(r, dict) else r)
r, _ = call('package_save', package='RS2McpLive', file=P + r'\RS2McpLive.upk', overwrite=True); print('== save', r)
r, _ = call('editor_status'); print('== status', r.get('running'), r.get('dialogs'))
