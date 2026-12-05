"""Game launch with a map and a mutator through each launcher, hidden; waits for the world to come up, then stops.
   python tests/game_test.py vngame|protected"""
import json, os, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp.protocol import call_tool
from rs2mcp.tools import run_tools  # noqa
from rs2mcp import env, win32

launcher = sys.argv[1]
onscreen = []; stop = False
def watch():
    while not stop:
        for p in run_tools._procs_under(env.cfg()['game_root']):
            for h in win32.top_windows(p):
                if win32.on_screen(h): onscreen.append(win32.text(h)[:40])
        time.sleep(0.05)
threading.Thread(target=watch, daemon=True).start()

v = json.loads(call_tool('game_launch', {'map': 'VNTE-CuChi', 'mutators': ['MutPlaytest.MutPlaytest'], 'launcher': launcher,
                                         'log_name': 'rs2mcp-gametest-%s.log' % launcher})['content'][0]['text'])
print('launch:', v['command_line'][-150:], '| hidden', v['hidden'])
r = call_tool('game_wait', {'until': r'up for play', 'collect': r'MutPlaytest|Mutator|LoadMap|Game class|up for play',
                            'silence_seconds': 90, 'timeout_seconds': 400, 'stop_game': True})
w = json.loads(r['content'][0]['text']) if not r['isError'] else r['content'][0]['text']
if isinstance(w, str): print('ERROR', w)
else:
    print('wait: %s after %ss | match: %s' % (w['reason'], w['seconds'], (w['match'] or '')[-120:]))
    for l in w['lines'][:12]: print('   ', l[:170])
    print('errors:', [e[:140] for e in w['errors'][:5]])
    print('stopped:', w.get('stopped'))
stop = True; time.sleep(0.1)
print('ON-SCREEN game window samples: %d %s' % (len(onscreen), sorted(set(onscreen))))
