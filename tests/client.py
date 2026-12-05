"""Tiny MCP stdio client for testing: python tests/client.py <tool> '<json args>' [<tool> '<json>' ...]
Starts server.py, initializes, lists tools, calls each tool and prints results (images summarized)."""
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
p = subprocess.Popen([sys.executable, os.path.join(HERE, 'server.py')], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=sys.stderr, cwd=HERE)
_id = [0]
def rpc(method, params=None, notify=False):
    msg = {'jsonrpc': '2.0', 'method': method, 'params': params or {}}
    if not notify: _id[0] += 1; msg['id'] = _id[0]
    p.stdin.write((json.dumps(msg) + '\n').encode()); p.stdin.flush()
    if notify: return None
    while True:
        line = p.stdout.readline()
        if not line: raise SystemExit('server closed')
        r = json.loads(line)
        if r.get('id') == _id[0]: return r
init = rpc('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'test', 'version': '0'}})
print('init:', init['result']['serverInfo'], init['result']['protocolVersion'])
rpc('notifications/initialized', notify=True)
tl = rpc('tools/list')['result']['tools']; print('tools:', len(tl))
args = sys.argv[1:]
for i in range(0, len(args), 2):
    name, a = args[i], json.loads(args[i + 1]) if i + 1 < len(args) else {}
    t0 = time.time(); r = rpc('tools/call', {'name': name, 'arguments': a})
    res = r.get('result') or r
    print('=== %s (%.1fs) isError=%s' % (name, time.time() - t0, res.get('isError')))
    for c in res.get('content', []):
        if c['type'] == 'image': print('[image %s, %d base64 chars]' % (c['mimeType'], len(c['data'])))
        else: print(c.get('text', '')[:int(os.environ.get('MAXOUT', '6000'))])
p.stdin.close(); p.wait(5)
