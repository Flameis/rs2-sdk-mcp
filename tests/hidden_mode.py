"""Hidden editor mode, end to end, recording every editor window that becomes visible (and for how long)."""
import base64, json, os, sys, threading, time, zlib, struct
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import editor_tools, content_tools  # noqa
from rs2mcp import win32
P = r'C:\rs2probe'
seen = {}; stop = False; T0 = time.time()


def watch():
    while not stop:
        for pid, _ in win32.processes('VNEditor.exe'):
            for h in win32.top_windows(pid):
                if win32.rect(h)[0] < -10000: continue
                k = (win32.cls(h), win32.text(h))
                first, last = seen.get(k, (time.time() - T0, 0))
                seen[k] = (first, time.time() - T0)
        time.sleep(0.1)


def call(t, **a):
    r = call_tool(t, a)
    txt = [c for c in r['content'] if c['type'] == 'text'][0]['text']
    img = [c for c in r['content'] if c['type'] == 'image']
    print('== %-20s %s %s' % (t, 'ERROR' if r['isError'] else '', txt.replace('\n', ' ')[:230]))
    return (json.loads(txt) if not r['isError'] and txt.startswith(('{', '[')) else txt), img


def png_mean(b64):
    d = base64.b64decode(b64); w, h = struct.unpack('>II', d[16:24])
    raw = b''; p = 8
    while p < len(d):
        n, = struct.unpack('>I', d[p:p + 4]); t = d[p + 4:p + 8]
        if t == b'IDAT': raw += d[p + 8:p + 8 + n]
        p += 12 + n
    px = zlib.decompress(raw)
    return sum(px) / len(px), (w, h)


threading.Thread(target=watch, daemon=True).start()
call('editor_start')
call('editor_status')
call('asset_import', file=P + r'\T_Png.png', package='RS2McpHidden', group='Tex', name='T_H')
call('asset_import', file=P + r'\TestCube.psk', package='RS2McpHidden', group='Mesh', name='SK_H')
call('package_save', package='RS2McpHidden', file=P + r'\RS2McpHidden.upk', overwrite=True)
call('editor_kismet', action='open')
call('editor_kismet', action='paste', text="Begin Object Class=SeqEvent_LevelLoaded Name=SeqEvent_LevelLoaded_0\n   ParentSequence=Sequence'Main_Sequence'\n   Name=\"SeqEvent_LevelLoaded_0\"\n   ObjectArchetype=SeqEvent_LevelLoaded'Engine.Default__SeqEvent_LevelLoaded'\nEnd Object\n")
call('object_list', class_name='SeqEvent_LevelLoaded')
_, img = call('editor_screenshot', window='UnrealKismet', scale=0.5)
if img: print('   kismet capture mean brightness %.1f size %s' % png_mean(img[0]['data']))
call('editor_kismet', action='close')
_, img = call('editor_screenshot', camera=[0, -600, 300, -3000, 16384, 0], scale=0.4)
if img: print('   main capture mean brightness %.1f size %s' % png_mean(img[0]['data']))
call('editor_build', what='geometry', timeout_seconds=120)
call('editor_map_check')
call('editor_status')
stop = True; time.sleep(0.3)
print('\nVISIBLE EDITOR WINDOWS DURING THE RUN (first seen .. last seen, seconds since start):')
for (c, t), (a, b) in sorted(seen.items(), key=lambda x: x[1][0]):
    print('   %6.1f .. %6.1f  (%4.1fs)  %-28s %r' % (a, b, b - a, c, t[:70]))
