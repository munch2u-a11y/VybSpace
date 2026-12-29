"""Workspace tools shared by Finch, local agents and command-line builders."""
import ast
import json
import re
import symtable
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile

ROOT = Path(os.environ.get('VYB_WORKSPACE', '.')).resolve()
PLAN = os.environ.get('VYB_MODE','plan') == 'plan'
SKIP = {'.git', '.venv', '__pycache__', 'node_modules', 'venv'}
SPECS = {
    'list_files': ('List source paths in the workspace.', []),
    'read_file': ('Read one text file. Use the exact path returned by list_files.', ['path']),
    'search': ('Find a literal string in project files. Returns file names and matching lines.', ['text']),
    'rename_component': ('Rename only the display label on one # vyb: declaration. Supply the old and new names, not whole lines.', ['path','old','new']),
    'replace_text': ('Replace one unique exact passage, preserving all other text. Checks Python syntax and verifies the saved file.', ['path','old','new']),
    'create_file': ('Create a new text file without replacing existing work. Checks Python syntax and reads back the result.', ['path','text']),
    'run_command': ('Run a command in the project. Quote arguments with spaces. No pipes or shell operators. Use the project Python for tests.', ['command'])
}
READ = {'list_files','read_file','search'}
if os.environ.get('VYB_READER') and os.environ.get('VYB_BLUEPRINT'):
    SPECS['install_behavior_runtime']=('Install the tested behaviors.py in this workspace for a requested build. Never overwrites changes.',[])
    for name,description in {
        'vyb_blueprint':'Read the design and scoped notes attached to this turn.',
        'vyb_skill':'Read the guide to implementing a VybSpace design in Python.',
        'vyb_check':'Check the current workspace with the actual VybSpace source reader.',
        'vyb_runtime':'Read the Python implementation of configured actions.'
    }.items():
        SPECS[name]=(description,[])
        READ.add(name)


def available():
    return {key:spec for key,spec in SPECS.items() if not PLAN or key in READ}


def tools():
    return [dict(type='function',function=dict(name=name,description=description,
            parameters=dict(type='object',properties={arg:{'type':'string'} for arg in args},
                            required=args,additionalProperties=False)))
            for name,(description,args) in available().items()]


def local(name):
    path=ROOT/name
    if path.resolve()!=path or ROOT not in path.parents or any(
            part in SKIP or part.startswith('.') for part in path.relative_to(ROOT).parts):
        raise ValueError('Use a workspace-relative path without hidden folders or links.')
    return path


def files():
    for folder,dirs,names in os.walk(ROOT):
        dirs[:]=sorted(d for d in dirs if not d.startswith('.') and d not in SKIP and not (Path(folder)/d).is_symlink())
        for name in sorted(names):
            path=Path(folder)/name
            if name.startswith('.') or path.is_symlink() or not path.is_file():
                continue
            yield str(path.relative_to(ROOT))


def check_references(old,new):
    """Catch an edited-away module definition still used by a direct call."""
    try:
        previous=ast.parse(old)
    except SyntaxError:
        return  # The change may itself be a syntax repair.
    names={node.name for node in previous.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))}
    # A misspelled annotation is valid Python but silently removes a board component.
    binding=r'(?mi)^[ \t]*#[ \t]*vyb:[^|\n]+\|'
    if len(re.findall(binding,new))<len(re.findall(binding,old.decode())):
        broken=set(re.findall(r'(?mi)^\s*#\s*(\w+):[^|\n]+\|[^|\n]+\|',new))-{'vyb'}
        if broken:
            raise ValueError('An architecture declaration was lost. Use # vyb: exactly. For a display rename use rename_component with path, old and new set to the two display names only.')
    current=symtable.symtable(new,'<workspace>','exec')
    bound={s.get_name() for s in current.get_symbols() if s.is_assigned() or s.is_imported()}
    missing=names-bound
    if missing:
        calls={node.func.id for node in ast.walk(ast.parse(new)) if isinstance(node,ast.Call) and isinstance(node.func,ast.Name)}
        if calls & missing:
            raise ValueError('Edit would remove a definition that is still called: '+', '.join(sorted(calls & missing)))


# vyb: tool | Save a change | Check the source, write it and verify the saved contents.
def save(path,text,original=None):
    if path.suffix=='.py':
        compile(text,str(path),'exec')
        if original is not None:
            check_references(original,text)
    path.parent.mkdir(parents=True,exist_ok=True)
    data=text.encode()
    if original is None:
        with path.open('xb') as out:
            out.write(data)
    else:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
            out.write(data)
        temp=Path(out.name)
        try:
            if path.resolve()!=path or path.read_bytes()!=original:
                raise ValueError('File changed while editing. Read the latest version first.')
            temp.chmod(stat.S_IMODE(path.stat().st_mode))
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    if path.read_bytes()!=data:
        raise ValueError('Read-back did not match the requested change.')
    return dict(saved=str(path.relative_to(ROOT)),read_back=True,bytes=len(data))


# vyb: tool | Workspace tools | Read source, make focused changes or run project checks.
def execute(name,args):
    if name not in available() or set(args)!=set(SPECS[name][1]) or any(type(v)!=str for v in args.values()):
        raise ValueError('Unavailable tool or incorrect arguments for '+name)
    if name=='install_behavior_runtime':
        path=local('behaviors.py')
        text=Path(os.environ['VYB_READER']).with_name('behaviors.py').read_text()
        if path.exists():
            if path.read_text()!=text:
                raise ValueError('A different behaviors.py exists. Review it before making changes.')
            return dict(existing='behaviors.py',read_back=True)
        return save(path,text)
    if name.startswith('vyb_'):
        command=[sys.executable,'-B',os.environ['VYB_READER'],name]
        return json.loads(subprocess.check_output(command,text=True))
    if name=='list_files':
        return list(files())
    if name=='search':
        hits=[]
        for filename in files():
            try:
                for line,text in enumerate(local(filename).read_text().splitlines(),1):
                    if args['text'] in text:
                        hits.append(f'{filename}:{line} {text}')
            except UnicodeError:
                continue
        return hits
    if name=='run_command':
        argv=shlex.split(args['command'])
        if not argv:
            raise ValueError('Enter a command.')
        if argv[0] in ('python','python3'):
            argv[0]=os.getenv('VYB_PYTHON',sys.executable)
        env=os.environ.copy()
        env.pop('VYB_FINCH',None)
        env.pop('VYB_MODEL',None)
        env['VYB_MODE']='plan'
        result=subprocess.run(argv,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,capture_output=True,text=True,errors='replace')
        return dict(exit=result.returncode,stdout=result.stdout,stderr=result.stderr)
    path=local(args['path'])
    if name=='read_file':
        return path.read_text()
    if name=='create_file':
        return save(path,args['text'])
    original=path.read_bytes()
    text=original.decode()
    old=args['old']
    if name=='rename_component':
        new=args['new'].strip()
        if not new or any(char in new for char in '|\n\r') or not old.strip() or path.suffix!='.py':
            raise ValueError('Supply plain names and a Python file.')
        pattern=r'(?mi)^([ \t]*#[ \t]*vyb:[^|\n]+\|[ \t]*)'+re.escape(old.strip())+r'(?=[ \t]*\|)'
        changed,count=re.subn(pattern,lambda match:match[1]+new,text)
        if count!=1 or ast.dump(ast.parse(changed))!=ast.dump(ast.parse(text)):
            raise ValueError('Expected one matching display label and unchanged Python behavior.')
        return dict(save(path,changed,original),label=new,python_unchanged=True)
    if not old or text.count(old)!=1:
        raise ValueError('Expected exactly one matching passage. Read the file and use a unique match.')
    return save(path,text.replace(old,args['new'],1),original)


def invoke(name,args):
    try:
        return execute(name,args)
    except (ValueError,TypeError,KeyError,SyntaxError,OSError,subprocess.SubprocessError) as exc:
        return {'error':str(exc)}


if __name__=='__main__':
    if len(sys.argv)==1:
        print(json.dumps(available(),indent=2))
    else:
        result=invoke(sys.argv[1],json.loads(sys.argv[2]) if len(sys.argv)>2 else {})
        print(json.dumps(result,ensure_ascii=False))
        if isinstance(result,dict) and ('error' in result or result.get('exit')):
            sys.exit(1)
