"""Read-only VybSpace tools for a connected design or a single builder turn."""
import json
import os
from pathlib import Path
import sys

from designs import designs
from indexer import index, inventory

HERE = Path(__file__).resolve().parent
TOOLS = {
    'vyb_blueprint': 'Read the connected blueprint, including scoped box and wire notes. Read again after design changes.',
    'vyb_skill': 'Read the VybSpace implementation and verification skill.',
    'vyb_check': 'Re-index current workspace Python and compare labels and direct calls with this design.',
    'vyb_runtime': 'Read the Python source used by the component tester for configured actions.',
}


def check(root, design):
    graph = index(root, inventory(root))
    nodes, edges = graph['nodes'], graph['edges']
    findings = list(graph['errors'])
    labels = {}
    for key, node in nodes.items():
        for tag in [node, *node.get('ops', [])]:
            name = tag.get('displayName') if tag is node else tag.get('title')
            if name:
                labels.setdefault(name, []).append((key, tag.get('declaredRole') or tag.get('role'), tag['line'], tag is node))
    resolved, matched = {}, 0
    boxes = design.get('boxes', [])
    wires = design.get('wires', [])
    requested = {}
    for box in boxes:
        if not box.get('source'):
            requested.setdefault(box['name'], []).append(box['id'])
    for box in boxes:
        ref, name, role = box['id'], box['name'], box['role']
        prefix = f'{ref} · {name}'
        source = box.get('source')
        if source in nodes and not box.get('custom'):
            resolved[ref] = source
            matched += 1
            findings.append(f'{prefix} — source {source}')
            continue
        if not source and len(requested.get(name,[]))>1:
            findings.append(prefix+' — duplicate design name. Use distinct names to check these boxes.')
            continue
        choices = labels.get(name, [])
        if source:
            choices = [entry for entry in choices if entry[0] == source]
        if len(choices) != 1:
            reason = 'ambiguous label' if choices else 'label missing'
            findings.append(f'{prefix} — {reason} · expected '+(box.get('readerLabel') or role))
            continue
        key, actual, line, function = choices[0]
        if actual != role:
            findings.append(f'{prefix} — role {actual}, expected {role} · {key} L{line}')
            continue
        if function:
            resolved[ref] = key
        matched += 1
        findings.append(f'{prefix} — label found · {key} L{line}')
    calls = {(e['a'], e['b']): e for e in edges if e['how']=='call'}
    signatures = [(e['a'],e['b'],e['method']) for e in wires]
    for wire in wires:
        a, b, method = wire['a'], wire['b'], wire['method']
        prefix = f"{wire['id']} · {a} → {b} · {method}"
        pair = resolved.get(a), resolved.get(b)
        edge = calls.get(pair)
        expected = wire.get('readerLabel') or method
        if signatures.count((a,b,method))>1:
            findings.append(prefix+' — multiple wires with this method and endpoints. Cannot distinguish them.')
        elif not all(pair):
            findings.append(prefix+' — cannot check a direct call without two uniquely resolved functions · expected '+expected)
        elif not edge:
            findings.append(prefix+' — no direct call resolved. Inspect data flow or runtime dispatch.')
        else:
            sites = [site for site in edge.get('wireSites', []) if site['method']==method]
            if len(sites)==1:
                findings.append(f"{prefix} — labeled call · {pair[0]} L{sites[0]['line']} → {pair[1]}")
                matched += 1
            else:
                reason = 'ambiguous call sites' if sites else 'method label missing on the call'
                findings.append(f"{prefix} — {reason} · {pair[0]} L{edge['line']} · expected {expected}")
    total = len(boxes)+len(wires)
    summary = (f'Source check · {matched}/{total} matched · {len(graph["errors"])} reader errors. '
               'Labels and direct calls only. Run a pulse to check behavior.')
    return dict(summary=summary, findings=findings, matched=matched, total=total, errors=graph['errors'])


def invoke(name, packet):
    if name=='vyb_skill':
        return (HERE/'skills'/'vybspace-builder'/'SKILL.md').read_text()
    if name=='vyb_runtime':
        return (HERE/'behaviors.py').read_text()
    if name=='vyb_blueprint':
        return packet['blueprint']
    if name=='vyb_check':
        return check(Path(packet['root']), packet['blueprint'])
    raise ValueError('Unknown VybSpace tool.')


def connected(root, design_id):
    book = designs(root, {})['book']
    for index, link in book.get('mcp', {}).items():
        if link['id'] == design_id and int(index) < len(book['versions']):
            return dict(root=str(root), blueprint={**link['blueprint'], 'workspace': str(root)})
    raise ValueError('Design disconnected or unavailable. Open Review blueprint → Connect MCP in VybSpace.')


def serve(load_packet):
    last_design = None
    # Stdio MCP uses one JSON-RPC message per line. No network listener or workspace writes.
    versions = ('2025-11-25','2025-06-18','2025-03-26','2024-11-05')
    for line in sys.stdin:
        reply = dict(jsonrpc='2.0', id=None)
        try:
            request = json.loads(line)
            if 'id' not in request:
                continue
            reply['id'] = request['id']
            method, params = request['method'], request.get('params') or {}
            if method=='initialize':
                requested = params.get('protocolVersion')
                result = dict(protocolVersion=requested if requested in versions else versions[0],
                              capabilities=dict(tools={}), serverInfo=dict(name='vybspace', version='1.0.0'),
                              instructions='Use vyb_skill and vyb_blueprint before building. Recheck source with vyb_check.')
            elif method=='ping':
                result = {}
            elif method=='resources/list':
                result = dict(resources=[])
            elif method=='resources/templates/list':
                result = dict(resourceTemplates=[])
            elif method=='tools/list':
                result = dict(tools=[dict(name=k,description=v,inputSchema=dict(type='object',properties={},additionalProperties=False),
                                         annotations=dict(readOnlyHint=True)) for k,v in TOOLS.items()])
            elif method=='tools/call':
                if params.get('arguments') or params.get('name') not in TOOLS:
                    raise ValueError('Expected a known VybSpace tool with no arguments.')
                try:
                    packet = load_packet()
                    name = params['name']
                    if name == 'vyb_check' and last_design is not None and last_design != packet['blueprint']:
                        raise ValueError('The design changed. Read vyb_blueprint again before checking the source.')
                    value = invoke(name, packet)
                    if name == 'vyb_blueprint':
                        last_design = value
                    text = value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)
                    result = dict(content=[dict(type='text',text=text)])
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    result = dict(isError=True,content=[dict(type='text',text=str(exc))])
            else:
                reply['error'] = dict(code=-32601,message='Method not found')
            if 'error' not in reply:
                reply['result'] = result
        except json.JSONDecodeError:
            reply['error'] = dict(code=-32700,message='Parse error')
        except (AttributeError, KeyError, ValueError, TypeError) as exc:
            reply['error'] = dict(code=-32602,message=str(exc))
        print(json.dumps(reply,ensure_ascii=False),flush=True)


if __name__=='__main__':
    if sys.argv[1:3] == ['--mcp', '--workspace']:
        root = Path(sys.argv[3]).resolve(strict=True)
        serve(lambda: connected(root, sys.argv[4]))
    else:
        path = sys.argv[2] if len(sys.argv)>2 else os.environ['VYB_BLUEPRINT']
        packet = json.loads(Path(path).read_text())
        if sys.argv[1]=='--mcp':
            serve(lambda: packet)
        else:
            print(json.dumps(invoke(sys.argv[1],packet),ensure_ascii=False))
