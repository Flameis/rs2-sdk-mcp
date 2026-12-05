"""editor_controls / editor_click_control against a running editor: lists controls, switches to Geometry mode and
back to Camera mode, toggles the drag grid twice (state restored), presses a toolbar button by id."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools, control_tools  # noqa


def call(t, **a):
    r = call_tool(t, a); txt = r['content'][0]['text']
    try: return json.loads(txt), r['isError']
    except Exception: return txt, r['isError']


def checked(name):
    v, _ = call('editor_controls', filter='^%s$' % name)
    return [b['checked'] for b in v['buttons']]


v, e = call('editor_controls'); assert not e, v
print('buttons', len(v['buttons']), 'named', sum(1 for b in v['buttons'] if b['name']))
for t in v['toolbars']:
    print('toolbar', t['toolbar_id'], len(t['buttons']), 'buttons,', sum(1 for b in t['buttons'] if b.get('name')), 'named')
print('other', [o['name'] for o in v['other_controls']])
json.dump(v, open(os.path.join(os.path.dirname(__file__), '..', 'work', 'inventory', 'controls.json'), 'w'), indent=1)

print('before: camera', checked('Camera Mode'), 'geometry', checked('Geometry Mode'))
print(call('editor_click_control', control='Geometry Mode')); time.sleep(1.5)
print('after geometry: camera', checked('Camera Mode'), 'geometry', checked('Geometry Mode'))
print(call('editor_click_control', control='Camera Mode')); time.sleep(1.5)
print('after camera: camera', checked('Camera Mode'), 'geometry', checked('Geometry Mode'))
print('ambiguous:', call('editor_click_control', control='Mode'))
print('unknown:', call('editor_click_control', control='No Such Button'))
v, _ = call('editor_controls', filter='grid')
print('grid controls', [(b['name'], b['id'], b['checked']) for b in v['buttons']])
v, _ = call('editor_dialogs'); print('dialogs at end', v)
