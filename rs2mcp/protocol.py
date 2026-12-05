"""Minimal MCP server over stdio (JSON-RPC 2.0, one JSON message per line). Standard library only.

Tools are plain Python functions registered with @tool. Their input schema is built from the signature: type hints
give the JSON types, Literal[...] gives enums, defaults make a parameter optional, and the docstring's "Args:"
section gives each parameter's description. A tool returns a str, a dict/list (sent as JSON text), an Image, or a
list mixing those. Raising ToolError (or any exception) returns an error result instead of failing the request.
"""
import base64, inspect, json, re, sys, threading, traceback, typing

PROTOCOL_VERSIONS = ('2025-06-18', '2025-03-26', '2024-11-05')
TOOLS = {}
RESOURCES = {}
_out_lock = threading.Lock()


class ToolError(Exception):
    pass


class Image:
    def __init__(self, data: bytes, mime='image/png'):
        self.data = data; self.mime = mime


def _schema_for(tp):
    origin = typing.get_origin(tp)
    args = typing.get_args(tp)
    if origin is typing.Union:
        rest = [a for a in args if a is not type(None)]
        return _schema_for(rest[0]) if len(rest) == 1 else {}
    if origin is typing.Literal:
        vals = list(args)
        t = 'integer' if all(isinstance(v, int) for v in vals) else 'string'
        return {'type': t, 'enum': vals}
    if origin in (list, typing.List):
        return {'type': 'array', 'items': _schema_for(args[0]) if args else {}}
    if origin in (dict, typing.Dict):
        return {'type': 'object'}
    return {str: {'type': 'string'}, int: {'type': 'integer'}, float: {'type': 'number'},
            bool: {'type': 'boolean'}, dict: {'type': 'object'}, list: {'type': 'array'}}.get(tp, {})


def _parse_doc(doc):
    """-> (description, {param: text}) from a Google-style docstring"""
    doc = inspect.cleandoc(doc or '')
    m = re.search(r'^Args:\s*$', doc, re.M)
    if not m: return doc.strip(), {}
    desc = doc[:m.start()].strip(); params = {}; cur = None
    for line in doc[m.end():].splitlines():
        mm = re.match(r'^\s{2,}(\w+)\s*(?:\([^)]*\))?:\s*(.*)$', line)
        if mm: cur = mm.group(1); params[cur] = mm.group(2).strip()
        elif cur and line.strip(): params[cur] += ' ' + line.strip()
        elif not line.strip(): cur = None
    return desc, params


def tool(name=None, read_only=False, destructive=False, idempotent=False, open_world=False, title=None):
    def deco(fn):
        n = name or fn.__name__
        desc, pdocs = _parse_doc(fn.__doc__)
        hints = typing.get_type_hints(fn)
        props, required = {}, []
        for pname, p in inspect.signature(fn).parameters.items():
            s = dict(_schema_for(hints.get(pname, str)))
            if pname in pdocs: s['description'] = pdocs[pname]
            if p.default is inspect.Parameter.empty: required.append(pname)
            elif p.default is not None: s['default'] = p.default
            props[pname] = s
        schema = {'type': 'object', 'properties': props}
        if required: schema['required'] = required
        ann = {'readOnlyHint': read_only, 'destructiveHint': destructive and not read_only,
               'idempotentHint': idempotent, 'openWorldHint': open_world}
        if title: ann['title'] = title
        TOOLS[n] = {'fn': fn, 'def': {'name': n, 'description': desc, 'inputSchema': schema, 'annotations': ann}}
        return fn
    return deco


def resource(uri, name, description, mime='text/markdown'):
    def deco(fn):
        RESOURCES[uri] = {'fn': fn, 'def': {'uri': uri, 'name': name, 'description': description, 'mimeType': mime}}
        return fn
    return deco


def _content(v):
    if isinstance(v, Image):
        return [{'type': 'image', 'data': base64.b64encode(v.data).decode('ascii'), 'mimeType': v.mime}]
    if isinstance(v, str):
        return [{'type': 'text', 'text': v}]
    if isinstance(v, tuple):
        out = []
        for x in v: out += _content(x)
        return out
    return [{'type': 'text', 'text': json.dumps(v, indent=1, default=str, ensure_ascii=False)}]


def _send(msg):
    data = (json.dumps(msg, ensure_ascii=False) + '\n').encode('utf-8')
    with _out_lock:
        sys.__stdout__.buffer.write(data); sys.__stdout__.buffer.flush()


def _log(*a):
    print(*a, file=sys.stderr, flush=True)


def call_tool(name, args):
    t = TOOLS.get(name)
    if not t: return {'content': [{'type': 'text', 'text': 'Unknown tool: %s' % name}], 'isError': True}
    try:
        res = t['fn'](**(args or {}))
        return {'content': _content(res), 'isError': False}
    except ToolError as e:
        return {'content': [{'type': 'text', 'text': str(e)}], 'isError': True}
    except TypeError as e:
        return {'content': [{'type': 'text', 'text': 'Bad arguments for %s: %s' % (name, e)}], 'isError': True}
    except Exception as e:
        return {'content': [{'type': 'text', 'text': '%s: %s\n%s' % (type(e).__name__, e, traceback.format_exc(limit=6))}], 'isError': True}


def _handle(msg, info):
    mid = msg.get('id'); method = msg.get('method'); params = msg.get('params') or {}
    if mid is None: return  # notification
    try:
        if method == 'initialize':
            ver = params.get('protocolVersion')
            result = {'protocolVersion': ver if ver in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                      'capabilities': {'tools': {'listChanged': False}, 'resources': {'listChanged': False}},
                      'serverInfo': {'name': info['name'], 'version': info['version']},
                      'instructions': info.get('instructions', '')}
        elif method == 'ping':
            result = {}
        elif method == 'tools/list':
            result = {'tools': [t['def'] for t in TOOLS.values()]}
        elif method == 'tools/call':
            result = call_tool(params.get('name'), params.get('arguments'))
        elif method == 'resources/list':
            result = {'resources': [r['def'] for r in RESOURCES.values()]}
        elif method == 'resources/templates/list':
            result = {'resourceTemplates': []}
        elif method == 'resources/read':
            r = RESOURCES.get(params.get('uri'))
            if not r: raise KeyError('unknown resource %s' % params.get('uri'))
            result = {'contents': [{'uri': params['uri'], 'mimeType': r['def']['mimeType'], 'text': r['fn']()}]}
        elif method == 'prompts/list':
            result = {'prompts': []}
        else:
            _send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': 'Method not found: %s' % method}}); return
        _send({'jsonrpc': '2.0', 'id': mid, 'result': result})
    except Exception as e:
        _send({'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32603, 'message': str(e)}})


def serve(info):
    # Anything a tool prints must not corrupt the protocol stream.
    sys.stdout = sys.stderr
    stdin = sys.stdin.buffer
    while True:
        line = stdin.readline()
        if not line: break
        line = line.strip()
        if not line: continue
        try:
            msg = json.loads(line)
        except Exception:
            _send({'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}}); continue
        msgs = msg if isinstance(msg, list) else [msg]
        for m in msgs:
            if m.get('method') == 'tools/call':
                threading.Thread(target=_handle, args=(m, info), daemon=True).start()
            else:
                _handle(m, info)
