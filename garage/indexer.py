"""Index source without importing or executing the workspace."""
import ast
import io
import tokenize
from content import resources, starter_values
import os
import re
from pathlib import Path

SKIP = {'venv', 'node_modules', '__pycache__', 'site-packages', 'dist', 'build', 'target'}
TEXT = {'.py', '.md', '.txt', '.toml', '.js', '.ts', '.css', '.html', '.yaml', '.yml', '.rs', '.sh', '.jsx', '.tsx', '.go', '.sql'}
SKILLS = {'skill.md', 'skills.md'}


def inventory(root):
    files = {}
    for folder, dirs, names in os.walk(root):
        base = Path(folder)
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in SKIP and not (base/d).is_symlink()]
        if base == root/'data' and (root/'inhabyt').is_file():
            dirs[:] = [d for d in dirs if d == 'skills']
        if (base/'pyvenv.cfg').exists():
            dirs.clear()
            continue
        for name in names:
            p = base/name
            if name.startswith('.') or p.suffix.lower() not in TEXT or p.is_symlink() or not p.is_file():
                continue
            if p.relative_to(root).parts[0] == 'data' and name.lower() not in SKILLS:
                continue
            s = p.stat()
            files[str(p.relative_to(root))] = (s.st_mtime_ns, s.st_size, s.st_ino)
    return files


def inner(body):
    for item in body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield item
        yield from inner(ast.iter_child_nodes(item))


def operations(body):
    """Line-level observations only where one source statement owns that line."""
    result = {}
    for n in body:
        if not isinstance(n,ast.stmt):
            continue
        expr = n
        if isinstance(n,ast.If) and n.body[0].lineno>n.test.end_lineno:
            expr=n.test
            item=dict(kind='decision',yes=n.body[0].lineno,no=n.orelse[0].lineno if n.orelse else None,end=n.end_lineno)
        elif isinstance(n,(ast.Assign,ast.AnnAssign,ast.AugAssign)):
            formula=isinstance(n,ast.AugAssign) or isinstance(n.value,(ast.Compare,ast.BoolOp,ast.BinOp,ast.UnaryOp,ast.IfExp,ast.DictComp,ast.ListComp,ast.SetComp))
            item=dict(kind='formula' if formula else 'value')
            target=n.targets[0] if isinstance(n,ast.Assign) else n.target
            if isinstance(target,ast.Name):
                item['target']=target.id
        elif isinstance(n,ast.Delete) or (isinstance(n,ast.Expr) and isinstance(n.value,ast.Call)
                and isinstance(n.value.func,ast.Attribute) and n.value.func.attr in
                {'append','extend','insert','pop','remove','sort','update','clear','add','discard','setdefault'}):
            item=dict(kind='collection')
        elif isinstance(n,ast.Return) and isinstance(n.value,(ast.Compare,ast.BoolOp,ast.BinOp,ast.UnaryOp,ast.IfExp)):
            item=dict(kind='formula')
        else:
            continue
        names={x.id for x in ast.walk(expr) if isinstance(x,ast.Name) and x.id!='self'}
        result[n.lineno]=dict(item,expr=ast.unparse(expr),names=sorted(names),line=n.lineno,
                              through=expr.end_lineno) if n.lineno not in result else None
    return [op for op in result.values() if op]


def declarations(source,path,errors,wires):
    # A label belongs to the immediately following statement or function.
    result={}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type!=tokenize.COMMENT or token.line[:token.start[1]].strip():
            continue
        line,text=token.start[0],token.string
        wire=re.match(r'^#\s*vyb-wire:\s*(.*)$',text,re.I)
        if wire:
            method,_,purpose=wire[1].partition('|')
            if method.strip() and purpose.strip():
                wires[path,line+1]=dict(method=method.strip(),purpose=purpose.strip())
            else:
                errors.append(f'{path}:{line} · Expected # vyb-wire: method | what passes here')
            continue
        match=re.match(r'^\s*#\s*vyb:\s*(.*)$',text,re.I)
        if not match:
            continue
        parts=[piece.strip() for piece in match[1].split('|',2)]
        if len(parts)!=3 or not all(parts):
            errors.append(f'{path}:{line} · Expected # vyb: role | name | what it does')
            continue
        role,name,description=parts
        role=role.lower()
        role={'worker':'branch','subagent':'branch','skills':'skill','tools':'tool','system':'engine'}.get(role,role)
        if role not in ('decision','formula','engine','memory','skill','tool','model','branch','output','prompt'):
            errors.append(f'{path}:{line} · Unknown Vyb role {role}')
            continue
        result[line+1]=dict(role=role,title=name,description=description)
    return result


def index(root, files):
    nodes, edges, errors, definitions = {}, {}, [], {}
    modules, classes, imports = {}, {}, {}
    annotations = {}
    prompts=[]
    starter={}
    wires={}
    sites={}
    for path in sorted(files):
        if Path(path).name.lower() in SKILLS:
            body = (root/path).read_text(errors='replace')
            desc = re.search(r'^description:\s*(.+)$', body, re.M)
            nodes[path] = dict(path=path, line=1, end=len(body.splitlines()), name=Path(path).parent.name or Path(path).name,
                               doc=desc[1] if desc else body.split('\n')[0], kind='skill')
        if not path.endswith('.py'):
            continue
        mod = path[:-3].replace('/', '.').removesuffix('.__init__')
        modules[mod] = path
        try:
            tree = ast.parse((root/path).read_bytes(), path)
        except (SyntaxError, ValueError) as e:
            errors.append(str(e))
            continue
        try:
            tags=declarations((root/path).read_text(errors='replace'),path,errors,wires)
        except (tokenize.TokenError,IndentationError) as exc:
            errors.append(f'{path} · Unable to read operation labels ({exc})')
            tags={}
        imports[path] = list(inner(tree.body))
        def visit(body, owner=''):
            for fn in body:
                name = owner + fn.name if hasattr(fn, 'name') else ''
                if isinstance(fn, ast.ClassDef):
                    classes[mod+'.'+name] = path
                    visit(fn.body, name+'.')
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                key = path+'#'+name
                group = next((ast.unparse(d) for d in fn.decorator_list if isinstance(d,ast.Call)
                              and ast.unparse(d.func).split('.')[-1]=='tool'), '')
                nodes[key] = dict(path=path, line=fn.lineno, end=fn.end_lineno, name=name, group=group,
                                  doc=ast.get_docstring(fn) or '', kind='tool' if group else 'function')
                definitions[key] = (mod, owner, list(inner(fn.body)))
                nodes[key]['ops']=operations(definitions[key][2])
                tag=tags.pop(fn.lineno,None)
                if tag:
                    nodes[key].update(displayName=tag['title'],declaredRole=tag['role'],doc=tag['description'])
                for op in nodes[key]['ops']:
                    tag=tags.pop(op['line'],None)
                    if tag:
                        op.update(tag)
                annotations[key] = {arg.arg:arg.annotation.id for arg in fn.args.args+fn.args.kwonlyargs
                                    if isinstance(arg.annotation,ast.Name)}
                visit(fn.body, name+'.')
        visit(tree.body)
        if path=='app.py':
            for slot,value in starter_values(tree).items():
                if 'app.py#'+slot in nodes:
                    starter[slot]=bool(value.value.strip())
            if starter and 'SKILL.md' in files and 'app.py#skills' in nodes:
                starter['skills']=bool((root/'SKILL.md').read_text(errors='replace').strip())
        for line in tags:
            errors.append(f'{path}:{line-1} · Put this label immediately above a function, assignment, list change or multi-line if.')
        for line,var,v in resources(tree):
            owners=[k for k,n in nodes.items() if n['path']==path and n['line']<line<=n['end']]
            owner=max(owners,key=lambda k:nodes[k]['line'],default=None)
            if not owner:
                owner=next((k for k,d in definitions.items() if nodes[k]['path']==path and
                            any(isinstance(x,ast.Name) and x.id==var for x in d[2])),None)
            name=nodes[owner]['name'] if owner else ''
            key=f'{path}#prompt:{line}'
            nodes[key]=dict(path=path,line=line,end=v.end_lineno,name='Specialist prompt' if name=='Agent.plan_task' else 'System prompt',
                            kind='prompt',variable=var,template=isinstance(v,ast.JoinedStr),owner=owner,doc='')
            if owner:
                prompts.append((owner,key,line))

    def resolve(symbol):
        if symbol in classes:
            symbol += '.__init__'
        parts = symbol.split('.')
        for i in range(len(parts)-1,0,-1):
            path = modules.get('.'.join(parts[:i]))
            if path:
                key = path+'#'+'.'.join(parts[i:])
                if key in nodes:
                    return key

    def link(a,b,label,line,how='call'):
        if b and b in nodes:
            edges.setdefault((a,b),dict(a=a,b=b,label=label,line=line,how=how))

    # Resolve simple constructor assignments such as self.skills = Skills(self).
    fields = {}
    scopes = {}
    for key,(mod,owner,body) in definitions.items():
        path = nodes[key]['path']
        scope = scopes[key] = {'self':mod+'.'+owner.rstrip('.')}
        for n in imports[path]+body:
            if isinstance(n,ast.ImportFrom):
                package = mod.split('.')[:-n.level] if n.level else []
                for alias in n.names:
                    scope[alias.asname or alias.name] = '.'.join(filter(None,[*package,n.module,alias.name]))
            if isinstance(n,ast.Import):
                for alias in n.names:
                    scope[alias.asname or alias.name] = alias.name if alias.asname else alias.name.split('.')[0]
        for n in body:
            if isinstance(n,ast.Assign) and isinstance(n.value,ast.Name) and n.value.id in annotations[key]:
                typ = annotations[key][n.value.id]
                symbol = scope.get(typ,mod+'.'+typ)
                if symbol in classes:
                    for target in n.targets:
                        if ast.unparse(target).startswith('self.'):
                            fields[(scope['self'],ast.unparse(target))] = symbol
            if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call):
                constructor = ast.unparse(n.value.func)
                symbol = scope.get(constructor,mod+'.'+constructor)
                if symbol in classes:
                    for target in n.targets:
                        var = ast.unparse(target)
                        if var.startswith('self.'):
                            fields[(scope['self'],var)] = symbol
                        else:
                            scope[var] = symbol
    for key,(mod,owner,body) in definitions.items():
        scope = scopes[key]
        for n in body:
            if not isinstance(n,ast.Call):
                continue
            call = ast.unparse(n.func)
            var,_,method = call.rpartition('.')
            if not var:
                symbol = scope.get(call,mod+'.'+call)
                parent = owner
                while parent and not resolve(symbol):
                    symbol = mod+'.'+parent+call
                    parent = parent.rstrip('.').rpartition('.')[0]
                    if parent:
                        parent += '.'
            else:
                obj = fields.get((scope['self'],var),scope.get(var,var))
                symbol = obj+'.'+method
            b = resolve(symbol)
            if b:
                label = 'BM25' if 'BM25.' in nodes[b]['name'] else method
                link(key,b,label,n.lineno)
                sites.setdefault((nodes[key]['path'],n.lineno),[]).append((key,b))
            if method=='read_text' and isinstance(n.func,ast.Attribute):
                obj = n.func.value
                if isinstance(obj,ast.Call) and obj.args and isinstance(obj.args[0],ast.Constant):
                    filename = obj.args[0].value
                    if isinstance(filename,str) and filename.lower() in SKILLS:
                        if ast.unparse(obj.func)=='Path(__file__).with_name':
                            link(key,str(Path(nodes[key]['path']).with_name(filename)),'read',n.lineno,'file')
                        elif ast.unparse(obj.func)=='Path':
                            link(key,filename,'read',n.lineno,'file')
            if method in ('glob','rglob') and n.args and isinstance(n.args[0],ast.Constant):
                pattern = n.args[0].value
                if isinstance(pattern,str) and Path(pattern).name.lower() in SKILLS:
                    for p in nodes:
                        if nodes[p]['kind']!='skill' or not Path(p).match(pattern):
                            continue
                        if key=='skills.py#Skills.refresh' and (root/'inhabyt').is_file() and not p.startswith('data/skills/'):
                            continue
                        link(key,p,'glob',n.lineno,'pattern')
    # A wire comment can only explain an independently resolved call site.
    for (path,line),tag in wires.items():
        calls=sites.get((path,line),[])
        if len(calls)!=1:
            errors.append(f'{path}:{line-1} · Put the wire above exactly one resolvable local call.')
            continue
        edge=edges[calls[0]]
        edge.setdefault('wireSites',[]).append(dict(line=line,**tag))
    for owner,key,line in prompts:
        link(owner,key,'instructions',line,'prompt')
    return dict(nodes=nodes,edges=list(edges.values()),errors=errors,files=sorted(files),starter=starter)
