"""Suite sequence with one step dropped per variant: python tests/bisect2.py A B C D ..."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools, content_tools  # noqa
from rs2mcp import editor as ed, win32
P = r'C:\rs2probe'
STEPS = [
    ('status', 'editor_status', {}),
    ('inside', 'editor_command', dict(commands=['OBJ LIST CLASS=StaticMesh INSIDE=RS2McpProbe', 'GAMEVER'])),
    ('menu', 'editor_menu', dict(filter='^Build')),
    ('windows', 'editor_windows', dict(filter='Content Browser')),
    ('refused', 'asset_import', dict(file=P + r'\T_Probe.tga', package='MutExtrasContent', name='T_No')),
    ('prefix_cmd', 'editor_command', dict(commands=['GAMEVER'])),
    ('prefix_classes', 'asset_factories', {}),
    ('tex', 'asset_import', dict(file=P + r'\T_Probe.tga', group='Tex', name='T_Diffuse')),
    ('texnorm', 'asset_import', dict(file=P + r'\with space\T_Space.tga', group='Tex', name='T_Normal',
                                     options={'CompressionSettings': 'TC_Normalmap', 'LODGroup': 'TEXTUREGROUP_WorldNormalMap'})),
    ('wav', 'asset_import', dict(file=P + r'\S_Probe.wav', group='Snd')),
    ('psk', 'asset_import', dict(file=P + r'\TestCube.psk', group='Mesh', name='SK_Cube')),
    ('obj', 'asset_import', dict(file=P + r'\SM_FromBrush.obj', group='Mesh', name='SM_Box')),
    ('fbx', 'asset_import', dict(file=P + r'\NewHeli.fbx', group='Mesh', name='SK_HeliFbx')),
    ('mic', 'asset_create', dict(factory='MaterialInstanceConstantFactoryNew', group='Mat', name='MIC_Test')),
    ('cue', 'asset_create', dict(factory='SoundCueFactoryNew', group='Snd', name='SC_Test')),
    ('dump', 'object_dump', dict(object_path='{pk}.Tex.T_Normal')),
    ('list', 'object_list', dict(package='{pk}')),
    ('exp_sm', 'object_export', dict(object_path='{pk}.Mesh.SM_Box', file=P + r'\out\SM_Box.obj')),
    ('exp_tex', 'object_export', dict(object_path='{pk}.Tex.T_Diffuse', file=P + r'\out\T_Diffuse.tga')),
]
VARIANTS = {'ALL': [], 'A': ['prefix_cmd', 'prefix_classes'], 'B': ['dump'], 'C': ['exp_sm', 'exp_tex'], 'D': ['texnorm', 'dump'],
            'E': ['cue'], 'F': ['fbx'], 'G': ['wav'], 'H': ['psk'], 'I': ['list'],
            'N1': ['status'], 'N2': ['inside'], 'N3': ['menu'], 'N4': ['windows'], 'N5': ['refused']}
for _k in list(VARIANTS): pass

for v in sys.argv[1:]:
    if not ed.editor_pids(): call_tool('editor_start', {})
    pk = os.environ.get('PKNAME') or ('RS2McpB2_' + v + str(int(time.time()) % 10000))
    for key, tool, a in STEPS:
        if key in VARIANTS[v] or (key == 'dump' and 'texnorm' in VARIANTS[v]): continue
        a = {k: (x.format(pk=pk) if isinstance(x, str) else x) for k, x in a.items()}
        if tool in ('asset_create', 'asset_import') and 'package' not in a: a['package'] = pk
        call_tool(tool, a)
    out = os.path.join(P, pk + '.upk')
    call_tool('package_save', {'package': pk, 'file': out, 'overwrite': True}); time.sleep(3)
    alive = bool(ed.editor_pids())
    print('VARIANT %s (dropped %s): saved=%s editor_alive=%s' % (v, VARIANTS[v], os.path.exists(out), alive), flush=True)
    if not alive:
        for pid, _ in win32.processes('VNEditor.exe'): win32.kill(pid)
        time.sleep(3)
