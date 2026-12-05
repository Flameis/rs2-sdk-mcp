"""After moving the hand-placed MutatorSettings.u out of BrewedPC: make, then -unattended runs on later starts."""
import glob, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp import proc, env

SCRIPT = env.user('Unpublished', 'CookedPC', 'Script')


def ms():
    f = os.path.join(SCRIPT, 'MutatorSettings.u')
    return time.strftime('%H:%M:%S', time.localtime(os.path.getmtime(f))) if os.path.exists(f) else 'absent'


def run(name, args='', unattended=False, label=''):
    j = proc.Job('t', name); r = proc.run_commandlet(j, name, args, unattended=unattended, timeout=600)
    txt = open(r['log'], encoding='utf-8', errors='replace').read()
    print('== %-26s exit=%s outdated=%s ambiguous=%s summary=%s dialogs=%s | MutatorSettings.u: %s' % (
        label or name, r['exit_code'], 'Scripts are outdated' in txt, 'Ambiguous' in txt, r['summary'],
        [d['text'][:60] for d in r['dialogs']], ms()))
    for m in r['source_messages'][:5]: print('    ', m)
    for e in [l for l in txt.splitlines() if 'Error, ' in l and 'reading attributes' not in l][:5]: print('    ', e.strip()[:200])
    return r


print('before: MutatorSettings.u:', ms())
run('make', label='make')
run('help', 'list', True, 'help list -unattended #1')
run('help', 'list', True, 'help list -unattended #2')
out = env.work('batchexport', 'after_move'); os.makedirs(out, exist_ok=True)
run('BatchExport', r'"C:\rs2probe\RS2McpSuite.upk" Texture2D TGA "%s"' % out, True, 'BatchExport -unattended')
print('exported:', os.listdir(out))
