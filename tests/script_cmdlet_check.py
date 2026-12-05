"""Does a stock script commandlet (ROGame's HelloWorld) run once the start-up script check passes? MutatorSettings
is taken out of ModPackages for the test only (no compile), and ROEditor.ini is restored byte-identical."""
import os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp import proc, env
from rs2mcp.tools import config_tools as c

INI = env.user('Config', 'ROEditor.ini'); BAK = env.work('t', 'ROEditor.before-scriptcmdlet.ini')
shutil.copy2(INI, BAK)
try:
    c.config_set(INI, 'ModPackages', 'ModPackages', 'MutatorSettings', 'remove')
    for name, un in (('HelloWorld', True), ('HelloWorld', False), ('ROGame.HelloWorldCommandlet', True), ('Simple', True)):
        j = proc.Job('t', name); r = proc.run_commandlet(j, name, '', unattended=un, timeout=240)
        txt = open(r['log'], encoding='utf-8', errors='replace').read()
        print('== %-28s unattended=%-5s exit=%s outdated=%s executing=%s | %s' % (
            name, un, r['exit_code'], 'Scripts are outdated' in txt, 'Executing Class' in txt, r['outcome'][:80]))
        print('    ', [l.strip()[:150] for l in txt.splitlines() if 'Executing' in l or 'HelloWorld' in l.replace('Command line', '')][:4])
finally:
    shutil.copy2(BAK, INI)
    print('ROEditor.ini restored:', open(INI, 'rb').read() == open(BAK, 'rb').read())
