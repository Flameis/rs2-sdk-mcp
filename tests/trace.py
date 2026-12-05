"""Runs commandlets with the engine's load/path logging un-suppressed (ROEngine.ini edited, then restored
byte-identical) and prints the lines about packages, paths and the commandlet lookup.
   python tests/trace.py <commandlet> [<commandlet> ...]      e.g. ROGame.HelloWorld MutExtras.MutExtras"""
import os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp import proc, env

INI = env.user('Config', 'ROEngine.ini')
BAK = env.work('t', 'ROEngine.before-trace.ini')
UNSUPPRESS = [b'Suppress=Dev\r\n', b'Suppress=DevLoad\r\n', b'Suppress=DevPath\r\n']
KEYS = re.compile(r'Executing|LoadMap|Game class|Commandlet|commandlet|Scripts are|DevLoad|DevPath|Dev:|package|Package|'
                  r'Unpublished|ModPackages|ScriptPaths|Paths|Loading|Failed|Can\'t find|Missing|not found', re.I)

shutil.copy2(INI, BAK)
try:
    b = open(INI, 'rb').read()
    for k in UNSUPPRESS: b = b.replace(k, b'', 1)
    open(INI, 'wb').write(b)
    for name in sys.argv[1:]:
        args = ''
        if '=' in name: name, args = name.split('=', 1)
        j = proc.Job('t', name)
        r = proc.run_commandlet(j, name, args, unattended='--unattended' in os.environ.get('TRACE', ''), timeout=180)
        print('=== %s exit %s | %s | %s' % (name, r['exit_code'], r['outcome'][:110], r['log']))
        lines = open(r['log'], encoding='utf-8', errors='replace').read().splitlines()
        hits = [l for l in lines if KEYS.search(l) and 'reading attributes' not in l and 'GConfig::Find' not in l]
        for l in hits[:int(os.environ.get('TRACE_MAX', '80'))]: print('   ', l[:230])
finally:
    shutil.copy2(BAK, INI)
    print('ROEngine.ini restored:', open(INI, 'rb').read() == open(BAK, 'rb').read())
