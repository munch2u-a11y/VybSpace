"""Project-owned instruction text. Python is parsed without importing the project."""
import ast
import hashlib
import os
import re
import stat
import tempfile
from pathlib import Path


def resources(tree):
    for stmt in ast.walk(tree):
        if not isinstance(stmt,(ast.Assign,ast.AnnAssign)):
            continue
        targets=stmt.targets if isinstance(stmt,ast.Assign) else [stmt.target]
        if len(targets)!=1 or not isinstance(targets[0],ast.Name):
            continue
        name=targets[0].id
        if name not in ('INSTRUCTIONS','SYSTEM','SYSTEM_PROMPT','SYSTEM_INSTRUCTIONS','system_prompt','system'):
            continue
        value=stmt.value
        if (isinstance(value,ast.Constant) and type(value.value) is str) or isinstance(value,ast.JoinedStr):
            yield stmt.lineno,name,value


def prompt_parts(value):
    if isinstance(value,ast.Constant):
        return value.value,{}
    text=''
    fields={}
    for part in value.values:
        if isinstance(part,ast.Constant):
            text+=part.value
        else:
            name=ast.unparse(part.value)
            title={'voice':'Voice','owner':'Specialist','Path(__file__).resolve()':'Agent location',
                   'datetime.now().astimezone()':'Local time'}.get(name,'Dynamic text')
            key='⟦'+title+' '+str(len(fields)+1)+'⟧'
            fields[key]=part
            text+=key
    return text,fields


def replace_value(raw,tree,value,text,fields):
    if isinstance(value,ast.Constant):
        replacement=repr(text)
        value.value=text
    else:
        pieces=re.split('(⟦[^⟦⟧]*⟧)',text)
        if pieces[1::2]!=list(fields):
            raise ValueError('Leave the dynamic fields in place and in their original order.')
        value.values=[fields[p] if i%2 else ast.Constant(p) for i,p in enumerate(pieces) if p]
        replacement=ast.unparse(value)
    lines=raw.splitlines(keepends=True)
    first=sum(map(len,lines[:value.lineno-1]))+value.col_offset
    last=sum(map(len,lines[:value.end_lineno-1]))+value.end_col_offset
    result=raw[:first]+replacement.encode()+raw[last:]
    parsed=ast.parse(result)
    if ast.dump(parsed)!=ast.dump(tree):
        raise ValueError('This template cannot be safely edited here.')
    compile(parsed,'<instructions>','exec')
    return result


# Only the opt-in starter exposes these top-level string settings on its board.
SLOTS = {'system_prompt':'INSTRUCTIONS', 'retrieve':'NOTES', 'tools':'TOOL_NAMES', 'work':'MODEL'}


def starter_values(tree):
    values = {stmt.targets[0].id: stmt.value for stmt in tree.body
              if isinstance(stmt, ast.Assign) and len(stmt.targets)==1
              and isinstance(stmt.targets[0], ast.Name) and isinstance(stmt.value, ast.Constant)}
    marker = values.get('VYB_STARTER')
    if not marker or marker.value != 1:
        return {}
    return {slot:values[name] for slot,name in SLOTS.items()
            if name in values and isinstance(values[name].value,str)}


def content(root,graph,data):
    slot=data.get('slot')
    if slot:
        if slot not in graph.get('starter',{}):
            raise ValueError('This setting is no longer available. Refresh the board.')
        path=root/('SKILL.md' if slot=='skills' else 'app.py')
    else:
        node=graph['nodes'].get(data['key'])
        if not node or node.get('library') or node['kind'] not in ('prompt','skill'):
            raise ValueError('Choose a local prompt or skill file.')
        path=root/node['path']
    if path.resolve()!=path or not path.is_file():
        raise ValueError('The source has moved.')
    raw=path.read_bytes()
    stamp=hashlib.sha256(raw).hexdigest()
    fields={}
    if path.suffix=='.py':
        tree=ast.parse(raw)
        if slot:
            value=starter_values(tree).get(slot)
        else:
            value=next((v for line,name,v in resources(tree) if line==node['line'] and name==node['variable']),None)
        if value is None:
            raise ValueError('The prompt has moved. Refresh the board.')
        text,fields=prompt_parts(value)
    else:
        text=raw.decode('utf-8')
    if 'text' not in data:
        result=dict(text=text,stamp=stamp,fields=list(fields))
        if slot in ('system_prompt','skills'):
            finch=Path(__file__).resolve().parent.parent/'Finch'
            source=finch/('app.py' if slot=='system_prompt' else 'SKILL.md')
            if source.is_file() and source.resolve()==source:
                sample=source.read_text()
                if slot=='system_prompt':
                    sample=next((v.value for _,name,v in resources(ast.parse(sample)) if name=='INSTRUCTIONS' and isinstance(v,ast.Constant)), '')
                result['example']=sample
        return result
    if stamp!=data.get('stamp'):
        raise ValueError('The file changed since you opened it. Reopen it to review the latest text.')
    new=data['text']
    if not isinstance(new,str) or (not new.strip() and slot not in ('skills','retrieve','tools')):
        raise ValueError('Enter some instructions before saving.')
    result=replace_value(raw,tree,value,new,fields) if path.suffix=='.py' else new.encode()
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(result)
    try:
        os.chmod(tmp.name,stat.S_IMODE(path.stat().st_mode))
        if path.resolve()!=path or path.read_bytes()!=raw:
            raise ValueError('The file changed during this edit.')
        os.replace(tmp.name,path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return dict(saved=path.read_bytes()==result)
