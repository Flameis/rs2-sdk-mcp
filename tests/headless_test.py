"""Headless import test through RS2McpTools: python tests/headless_test.py [--unattended]"""
import sys, json, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import headless_tools, content_tools  # noqa
P = r'C:\rs2probe'
unatt = '--unattended' in sys.argv
pk = 'RS2McpHeadless' + ('U' if unatt else '')
out = os.path.join(P, pk + '.upk')
cmds = [
    r'NEW TextureFactory PACKAGE=%s GROUP=Tex NAME=T_D FILE="%s\T_Probe.tga"' % (pk, P),
    'SET TextureFactory LODGroup TEXTUREGROUP_WorldNormalMap',
    'SET TextureFactory CompressionSettings TC_Normalmap',
    r'NEW TextureFactory PACKAGE=%s GROUP=Tex NAME=T_N FILE="%s\with space\T_Space.tga"' % (pk, P),
    r'NEW SoundFactory PACKAGE=%s GROUP=Snd NAME=S_W FILE="%s\S_Probe.wav"' % (pk, P),
    r'NEW SkeletalMeshFactory PACKAGE=%s GROUP=Mesh NAME=SK_Psk FILE="%s\TestCube.psk"' % (pk, P),
    r'NEW StaticMeshFactory PACKAGE=%s GROUP=Mesh NAME=SM_Ase FILE="%s\SM_cube.ase"' % (pk, P),
    r'NEW FbxFactory PACKAGE=%s GROUP=Mesh NAME=SM_FbxStatic FILE="%s\fbx\cube_static.fbx"' % (pk, P),
    r'NEW FbxFactory PACKAGE=%s GROUP=Mesh NAME=SK_FbxSkinned FILE="%s\fbx\cube_skinned.fbx"' % (pk, P),
    'NEW MaterialInstanceConstantFactoryNew PACKAGE=%s GROUP=Mat NAME=MIC_A' % pk,
    'OBJ SAVEPACKAGE PACKAGE=%s FILE="%s"' % (pk, out),
]
if os.path.exists(out): os.remove(out)
r = json.loads(call_tool('headless_exec', {'commands': cmds, 'unattended': unatt, 'wait_seconds': 600})['content'][0]['text'])
res = r.get('result', {})
print('status', r['status'], 'exit', res.get('exit_code'), 'executed', res.get('executed'), 'outcome', res.get('outcome'),
      'dialogs', res.get('dialogs'), 'log', res.get('log'))
for l in res.get('output', []):
    if any(k in l for k in ('RS2MCP', 'Factory', 'Failed', 'Unrecognized', 'Warning', 'Error', 'Moving', 'FBX', 'Fbx',
                            'Reading', 'SET', 'Set ', 'outdated', 'Cmd:')):
        print('  ', l[:220])
print('saved file:', os.path.exists(out))
if os.path.exists(out):
    info = json.loads(call_tool('package_info', {'package': out})['content'][0]['text'])
    for e in info['export_list']: print('   E', e['class'], e['object'], e['size'])
    for o in ('T_N', 'SK_FbxSkinned', 'SM_FbxStatic'):
        t = json.loads(call_tool('package_object', {'package': out, 'export': o})['content'][0]['text']) \
            if any(e['object'].endswith(o) for e in info['export_list']) else None
        if t: print('---', o); print('\n'.join(t['text'].splitlines()[:14]))
