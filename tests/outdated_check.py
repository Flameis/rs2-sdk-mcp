"""Does the 'Scripts are outdated' check pass only on the first engine start after make (before the start-up
renames the compiled MutatorSettings.u away)? Also: which commandlet name forms resolve."""
import glob, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rs2mcp import proc, env

SCRIPT = env.user('Unpublished', 'CookedPC', 'Script')


def ms():
    f = os.path.join(SCRIPT, 'MutatorSettings.u')
    n = len(glob.glob(os.path.join(SCRIPT, 'MutatorSettings.u[0-9]*')))
    return '%s (numbered copies: %d)' % (time.strftime('%H:%M:%S', time.localtime(os.path.getmtime(f))) if os.path.exists(f) else 'absent', n)


def run(name, args='', unattended=False, label=''):
    j = proc.Job('t', name); r = proc.run_commandlet(j, name, args, unattended=unattended, timeout=240)
    txt = open(r['log'], encoding='utf-8', errors='replace').read()
    amb = [l.strip()[:200] for l in txt.splitlines() if 'Ambiguous' in l or 'Error moving' in l]
    print('== %-34s unattended=%-5s exit=%s outdated_error=%s executed=%s | %s' % (
        label or name, unattended, r['exit_code'], 'Scripts are outdated' in txt, 'Executing Class' in txt, r['outcome'][:90]))
    for a in amb[:3]: print('     ', a)
    print('   MutatorSettings.u in Script:', ms())


print('start: MutatorSettings.u in Script:', ms())
run('make', label='make')
run('help', 'list', True, 'help list #1 after make')
run('help', 'list', True, 'help list #2')
for n in ('HelloWorld', 'HelloWorldCommandlet', 'ROGame.HelloWorldCommandlet'):
    run(n, '', False, n)
