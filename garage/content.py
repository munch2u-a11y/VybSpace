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


def content(root,graph,data):
    key=data['key']
    node=graph['nodes'].get(key)
    if not node or node.get('library') or node['kind'] not in ('prompt','skill'):
        raise ValueError('Choose a local prompt or skill file.')
    path=root/node['path']
    if path.resolve()!=path or not path.is_file():
        raise ValueError('The source has moved.')
    raw=path.read_bytes()
    stamp=hashlib.sha256(raw).hexdigest()
    fields={}
    if node['kind']=='prompt':
        tree=ast.parse(raw)
        value=next((v for line,name,v in resources(tree) if line==node['line'] and name==node['variable']),None)
        if value is None:
            raise ValueError('The prompt has moved. Refresh the board.')
        text,fields=prompt_parts(value)
    else:
        text=raw.decode('utf-8')
    if 'text' not in data:
        return dict(text=text,stamp=stamp,fields=list(fields))
    if stamp!=data.get('stamp'):
        raise ValueError('The file changed since you opened it. Reopen it to review the latest text.')
    new=data['text']
    if not isinstance(new,str) or not new.strip():
        raise ValueError('Enter some instructions before saving.')
    result=replace_value(raw,tree,value,new,fields) if node['kind']=='prompt' else new.encode()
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
