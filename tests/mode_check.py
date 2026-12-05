"""Does clicking Geometry Mode actually change the mode? Geometry mode opens its tool window; Camera mode closes it."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools, control_tools  # noqa
from rs2mcp import editor as ed, win32


def tops():
    p = ed.pid()
    return sorted({win32.text(h) for h in win32.top_windows(p, visible=False) if win32.text(h)})


def call(t, **a):
    r = call_tool(t, a); return r['content'][0]['text'], r['isError']


before = tops()
print(call('editor_click_control', control='Geometry Mode')); time.sleep(2)
geo = tops(); print('new after Geometry:', sorted(set(geo) - set(before)))
print(call('editor_click_control', control='Camera Mode')); time.sleep(2)
cam = tops(); print('gone after Camera:', sorted(set(geo) - set(cam)), '| new:', sorted(set(cam) - set(geo)))
print(call('editor_click_control', control='Toggle Drag Grid')); time.sleep(1)
print(json.loads(call('editor_controls', filter='Toggle Drag Grid')[0])['buttons'])
print(call('editor_click_control', control='Toggle Drag Grid')); time.sleep(1)
print(json.loads(call('editor_controls', filter='Toggle Drag Grid')[0])['buttons'])
