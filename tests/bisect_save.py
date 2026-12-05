"""Which object type makes OBJ SAVEPACKAGE abort? Each case: fresh editor, create, save, report.
   python tests/bisect_save.py soundcue texexport texspace mic"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools, content_tools  # noqa
from rs2mcp import editor as ed, win32

P = r'C:\rs2probe'
CASES = {
    'soundcue': [('asset_create', dict(factory='SoundCueFactoryNew', name='SC_A'))],
    'texexport': [('asset_import', dict(file=P + r'\T_Probe.tga', name='T_A')),
                  ('object_export', dict(object_path='{pk}.T_A', file=P + r'\out\T_A.tga'))],
    'texspace': [('asset_import', dict(file=P + r'\with space\T_Space.tga', name='T_S'))],
    'mic': [('asset_create', dict(factory='MaterialInstanceConstantFactoryNew', name='MIC_A'))],
    'ase': [('asset_import', dict(file=P + r'\SM_FromBrush.obj', name='SM_A'))],
    'fbxfail': [('asset_import', dict(file=P + r'\T_Probe.tga', name='T_A')),
                ('asset_import', dict(file=P + r'\NewHeli.fbx', name='SK_F', group='Mesh'))],
    'nofbx': [('asset_import', dict(file=P + r'\T_Probe.tga', group='Tex', name='T_D')),
              ('asset_import', dict(file=P + r'\S_Probe.wav', group='Snd')),
              ('asset_import', dict(file=P + r'\TestCube.psk', group='Mesh', name='SK_C')),
              ('asset_import', dict(file=P + r'\SM_FromBrush.obj', group='Mesh', name='SM_B')),
              ('asset_create', dict(factory='MaterialInstanceConstantFactoryNew', group='Mat', name='MIC_T')),
              ('asset_create', dict(factory='SoundCueFactoryNew', group='Snd', name='SC_T'))],
}
CASES['full'] = CASES['nofbx'][:4] + [('asset_import', dict(file=P + r'\NewHeli.fbx', group='Mesh', name='SK_F'))] + CASES['nofbx'][4:] + [
    ('object_dump', dict(object_path='{pk}.Tex.T_D')), ('object_list', dict(package='{pk}')),
    ('object_export', dict(object_path='{pk}.Mesh.SM_B', file=P + r'\out\SM_B.obj')),
    ('object_export', dict(object_path='{pk}.Tex.T_D', file=P + r'\out\T_D.tga'))]
CASES['insidemissing'] = [('editor_command', dict(commands=['OBJ LIST CLASS=StaticMesh INSIDE=RS2McpNotLoaded'])),
                          ('asset_import', dict(file=P + r'\T_Probe.tga', name='T_A'))]
CASES['smexport'] = [CASES['nofbx'][3], ('object_export', dict(object_path='{pk}.Mesh.SM_B', file=P + r'\out\SM_B.obj'))]


def txt(r): return r['content'][0]['text'][:300].replace('\n', ' ')


for case in sys.argv[1:]:
    if not ed.editor_pids():
        print('start:', txt(call_tool('editor_start', {})))
    pk = 'RS2McpBisect_' + case
    for tool, a in CASES[case]:
        a = {k: (v.format(pk=pk) if isinstance(v, str) else v) for k, v in a.items()}
        if tool in ('asset_create', 'asset_import'): a['package'] = pk
        print(case, tool, '->', txt(call_tool(tool, a)))
    out = os.path.join(P, pk + '.upk')
    r = call_tool('package_save', {'package': pk, 'file': out, 'overwrite': True})
    time.sleep(3)
    alive = bool(ed.editor_pids())
    print('CASE %s: saved=%s editor_alive=%s' % (case, os.path.exists(out), alive))
    if not alive:
        for pid, _ in win32.processes('VNEditor.exe'): win32.kill(pid)
        time.sleep(3)
