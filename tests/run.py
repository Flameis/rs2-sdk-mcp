"""Calls tools through protocol.call_tool (same path as MCP requests) and prints compact results.
   python tests/run.py <suite>     suites: offline, ini, editor, content, commandlets, anim, publish"""
import json, os, shutil, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools, content_tools, commandlet_tools, config_tools, source_tools, run_tools, publish_tools, headless_tools  # noqa
MAX = int(os.environ.get('MAXOUT', '1500'))
FAILS = []


def call(_tool, **a):
    t0 = time.time(); r = call_tool(_tool, a)
    txt = '\n'.join(c.get('text', '[image %d chars]' % len(c.get('data', ''))) for c in r['content'])
    print("=== %s %s (%.1fs)%s" % (_tool, json.dumps(a)[:160], time.time() - t0, '  ** ERROR **' if r['isError'] else ''))
    print(txt[:MAX]); print()
    if r["isError"]: FAILS.append(_tool)
    try: return json.loads(r['content'][0]['text'])
    except Exception: return txt


def offline():
    call('sdk_environment')
    call('config_files')
    call('config_read', file='ROEditor.ini', section='ModPackages')
    call('mod_packages')
    call('mod_list')
    call('source_class', name='ROMutator')
    call('source_subclasses', name='ROMutator', recursive=False)
    call('source_search', pattern=r'exec function AddBots', scope='sdk', max_results=5)
    for t in ('exec', 'kismet', 'placeable', 'config', 'editor_commands', 'key_bindings'):
        r = call('sdk_reference', topic=t, limit=3)
    call('sdk_reference', topic='kismet', filter='Objective', package='ROGame', limit=8)
    call('package_find', pattern='^ENV_VN_US_Sandbags$')
    call('package_info', package='ENV_VN_US_Sandbags', limit=5)
    call('package_info', package=r'C:\rs2probe\RS2McpProbe.upk')
    call('package_object', package=r'C:\rs2probe\RS2McpProbe.upk', export='T_Norm')
    call('umodel_list', package='ENV_VN_US_Sandbags')
    call('mesh_file_info', path=r'C:\rs2probe\TestCube.psk')
    call('frontend_profiles')
    call('frontend_profile', name='29th Extras')
    call('log_list', limit=5)
    call('log_read', tail=5)
    call('sdk_processes')


def ini():
    src = os.path.join(os.environ['USERPROFILE'], 'Documents', 'My Games', 'Rising Storm 2', 'ROGame', 'Config', 'ROEditor.ini')
    d = os.path.join(HERE, 'work', 't'); os.makedirs(d, exist_ok=True)
    cp = os.path.join(d, 'ROEditor_copy.ini'); shutil.copy2(src, cp)
    call('config_set', file=cp, section='ModPackages', key='ModPackages', value='ZZTest', mode='add')
    call('config_set', file=cp, section='ModPackages', key='ModPackages', value='ZZTest', mode='remove')
    same = open(cp, 'rb').read() == open(src, 'rb').read()
    print('ROUND TRIP add+remove byte-identical:', same)
    call('config_set', file=cp, section='NewSection.Test', key='Foo', value='1')
    call('config_set', file=cp, section='NewSection.Test', key='Foo', value='2', mode='replace')
    call('config_read', file=cp, section='NewSection.Test')
    call('config_set', file='DefaultEngine.ini', section='X', key='Y', value='1')   # must refuse (game install)
    if not same: FAILS.append('ini round trip')


P = r'C:\rs2probe'


def editor():
    call('editor_status')
    call('editor_command', commands=['OBJ LIST CLASS=StaticMesh INSIDE=RS2McpProbe', 'GAMEVER'])
    call('editor_menu', filter='^Build')
    call('editor_windows', filter='Content Browser')
    call('asset_factories')
    # guard: existing package name on disk must be refused
    call('asset_import', file=P + r'\T_Probe.tga', package='MutExtrasContent', name='T_ShouldNotExist')
    pk = 'RS2McpSuite'
    call('asset_import', file=P + r'\T_Probe.tga', package=pk, group='Tex', name='T_Diffuse')
    call('asset_import', file=P + r'\with space\T_Space.tga', package=pk, group='Tex', name='T_Normal',
         options={'CompressionSettings': 'TC_Normalmap', 'LODGroup': 'TEXTUREGROUP_WorldNormalMap'})
    call('asset_import', file=P + r'\S_Probe.wav', package=pk, group='Snd')
    call('asset_import', file=P + r'\TestCube.psk', package=pk, group='Mesh', name='SK_Cube')
    call('asset_import', file=P + r'\SM_FromBrush.obj', package=pk, group='Mesh', name='SM_Box')
    call('asset_import', file=P + r'\NewHeli.fbx', package=pk, group='Mesh', name='SK_HeliFbx')
    call('asset_create', factory='MaterialInstanceConstantFactoryNew', package=pk, group='Mat', name='MIC_Test')
    call('asset_create', factory='SoundCueFactoryNew', package=pk, group='Snd', name='SC_Test')
    call('object_dump', object_path=pk + '.Tex.T_Normal')
    call('object_list', package=pk)
    call('object_export', object_path=pk + '.Mesh.SM_Box', file=P + r'\out\SM_Box.obj')
    call('object_export', object_path=pk + '.Tex.T_Diffuse', file=P + r'\out\T_Diffuse.tga')
    call('package_save', package=pk, file=P + r'\RS2McpSuite.upk', overwrite=True)
    call('package_info', package=P + r'\RS2McpSuite.upk')
    call('editor_kismet', action='open')
    call('editor_kismet', action='paste', text='Begin Object Class=SeqEvent_LevelLoaded Name=SeqEvent_LevelLoaded_0\n'
         '   ObjInstanceVersion=3\n   ParentSequence=Sequence\'Main_Sequence\'\n   ObjPosX=0\n   ObjPosY=0\n'
         '   Name="SeqEvent_LevelLoaded_0"\n   ObjectArchetype=SeqEvent_LevelLoaded\'Engine.Default__SeqEvent_LevelLoaded\'\nEnd Object\n')
    call('object_list', class_name='SeqEvent_LevelLoaded')
    call('editor_screenshot', window='UnrealKismet', path=P + r'\out\kismet.png', inline=False)
    call('editor_kismet', action='close')
    call('editor_screenshot', camera=[0, -600, 300, -3000, 16384, 0], path=P + r'\out\main.png', scale=0.4)
    call('editor_build', what='geometry', timeout_seconds=120)
    call('editor_map_check')
    call('editor_save_map', path=P + r'\RS2McpProbeMap.roe')
    call('editor_export_t3d', path=P + r'\out\world.t3d', what='world')
    call('editor_dialogs')


if __name__ == '__main__':
    for s in sys.argv[1:]: globals()[s]()
    print('FAILED CALLS:', FAILS or 'none')
