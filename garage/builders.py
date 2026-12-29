"""Builder selection and text tool protocol. The server never imports agent code."""
import difflib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve().parent
FINCH=HERE.parent/'Finch'
TOOLS=FINCH/'workbench.py'


def commands(specs):
    result={}
    if shutil.which('claude'):
        result['Claude Code']=['claude','-p','--permission-mode','acceptEdits']
    if shutil.which('gemini'):
        result['Gemini CLI']=['gemini','-p','{prompt}']
    for spec in specs or []:
        name,sep,command=spec.partition('=')
        argv=shlex.split(command)
        if not sep or not name.strip() or not argv or not shutil.which(argv[0]):
            raise ValueError('Expected --builder "Name=installed-command [arguments]"')
        result[name.strip()]=argv
    return result


def isolate(argv,root,plan):
    if not shutil.which('bwrap'):
        raise ValueError('Install bubblewrap for workspace builders on Linux.')
    cmd=['bwrap','--die-with-parent','--unshare-pid','--ro-bind','/','/','--dev','/dev','--proc','/proc']
    if not any(path.is_relative_to('/tmp') for path in (root,HERE)):
        cmd+=['--tmpfs','/tmp']
    if not plan:
        cmd+=['--bind',str(root),str(root)]
    return cmd+['--chdir',str(root),'--',*argv]


def snapshot(root,files):
    result={}
    for name in files:
        path=root/name
        if name.startswith('@habitus/') or path.resolve()!=path or not path.is_file():
            continue
        result[name]=path.read_text(errors='replace')
    return result


def changes(before,after):
    for name in sorted(before.keys()|after.keys()):
        if before.get(name)!=after.get(name):
            diff=difflib.unified_diff(before.get(name,'').splitlines(keepends=True),
                                      after.get(name,'').splitlines(keepends=True),
                                      'before/'+name,'after/'+name)
            yield dict(path=name,diff=''.join(diff),action='created' if name not in before else 'removed' if name not in after else 'edited')


def reader_args(path):
    if not path:
        return []
    args=['-B',str(HERE/'reader.py'),'--mcp',str(path)]
    config='mcp_servers.vybspace={command='+json.dumps(sys.executable)+',args='+json.dumps(args)+'}'
    return ['-c',config]


def reader_env(path):
    if not path:
        return {}
    return dict(VYB_BLUEPRINT=str(path), VYB_READER=str(HERE/'reader.py'))


def start(options,graph,data,project,cli,blueprint=None):
    root=Path(graph['root'])
    choice=data['builder']
    plan=bool(data.get('plan'))
    packet=dict(message=data['message'],history=data.get('history',[]))
    env=dict(os.environ,VYB_WORKSPACE=str(root),VYB_MODE='plan' if plan else 'edit',
             VYB_PYTHON=graph['python'],VYB_TOOLS=str(TOOLS),PYTHONDONTWRITEBYTECODE='1')
    env.update(reader_env(blueprint))
    env.pop('VYB_FINCH',None)
    if project and project.get('starter') and project['entry']=='app.py':
        # The starter speaks Finch's native chat protocol. Keep its own tool
        # selection instead of adding the generic bridge's entire tool menu.
        entry=Path(project['root'])/'app.py'
        if entry.resolve()!=entry or not entry.is_file():
            raise ValueError('Builder entry is missing or linked.')
        argv=[project['python'],'-B','-u',str(entry)]
        env.update(VYB_AGENT=project['root'], VYB_FINCH='1')
    elif choice=='finch' or choice.startswith('ollama:'):
        argv=[sys.executable,'-B','-u',str(FINCH/'app.py')]
        env['VYB_FINCH']='1'
        if choice.startswith('ollama:'):
            env['VYB_MODEL']=choice.removeprefix('ollama:')
    else:
        argv=[sys.executable,'-B','-u',str(HERE/'builders.py')]
        if project:
            entry=Path(project['root'])/project['entry']
            if not entry.is_file() or entry.resolve()!=entry:
                raise ValueError('Builder entry is missing or linked.')
            packet['argv']=[project['python'],'-B','-u',str(entry),*project['params']]
            env['VYB_AGENT']=project['root']
            env['INHABYT_DATA']=str(Path(project['root'])/'data')
        elif choice.startswith('cli:') and choice[4:] in cli:
            packet['argv']=cli[choice[4:]]
            if plan and packet['argv']==['claude','-p','--permission-mode','acceptEdits']:
                packet['argv']=['claude','-p','--permission-mode','plan']
        else:
            raise ValueError('Builder unavailable. Choose another builder.')
    child=subprocess.Popen(isolate(argv,root,plan),env=env,**options)
    with child.stdin:
        child.stdin.write(json.dumps(packet))
    return child,None


def bridge():
    # Runs inside the target's filesystem boundary.
    sys.path.insert(0,str(FINCH))
    from workbench import available,invoke
    turn=json.load(sys.stdin)
    mode=os.environ['VYB_MODE']
    contract="""You are the builder for the current VybSpace workspace. Your working directory is the target.
You may use your own tools. To request one workspace operation, respond with ONLY one JSON object:
{"vyb_tool":"read_file","args":{"path":"app.py"}}
The tool result will come back to you. End with a plain text answer. Never invent actions.
Use rename_component for a display name. A write receipt checks file contents only. Run search or another requested check yourself before claiming it ran.
Available tools with required string arguments:
"""
    menu=[]
    for name,(description,args) in available().items():
        request={'vyb_tool':name,'args':{k:'<'+k+'>' for k in args}}
        menu.append(description+'\n'+json.dumps(request))
    context=[contract+'\n'.join(menu)+'\nMode: '+mode]
    if mode=='plan':
        context.append('Read only. Do not change files or perform external actions.')
    context.extend(m['role']+': '+m['content'] for m in turn['history'])
    context.append(turn['message'])
    invalid=set()
    while True:
        message='\n\n'.join(context)
        argv=[s.replace('{prompt}',message) for s in turn['argv']]
        stdin='' if any('{prompt}' in s for s in turn['argv']) else message+'\n'
        result=subprocess.run(argv,input=stdin,stdout=subprocess.PIPE,text=True,errors='replace')
        text=result.stdout.strip()
        if result.returncode:
            raise RuntimeError(text or f'Builder exited with status {result.returncode}. Check process diagnostics.')
        if not text:
            raise RuntimeError('Builder returned no answer.')
        try:
            fence=chr(96)*3
            reply=json.loads(text.removeprefix(fence+'json').removesuffix(fence).strip())
        except ValueError:
            reply=None
        if not isinstance(reply,dict) or not isinstance(reply.get('vyb_tool'),str):
            if '"vyb_tool"' in text or (isinstance(reply,dict) and len(reply)==1 and next(iter(reply)) in available()):
                if text in invalid:
                    raise ValueError('Builder repeated a malformed tool request. No embedded action was executed.')
                invalid.add(text)
                context.append('No tool ran. Send only one JSON object with keys vyb_tool and args using the exact format from the tool menu. Do not add any prose until you have the result.')
                continue
            print(json.dumps(dict(answer=text)),flush=True)
            return
        name,args=reply['vyb_tool'],reply.get('args',{})
        if not isinstance(args,dict):
            raise ValueError('Builder tool arguments must be an object.')
        evidence=invoke(name,args)
        print(json.dumps(dict(tool=name,args=args,result=evidence)),flush=True)
        context.extend(('Assistant: '+text,'Tool result: '+json.dumps(evidence,ensure_ascii=False)))
        if name=='read_file':
            context.append('For a # vyb: display rename use only {"vyb_tool":"rename_component","args":{"path":"app.py","old":"exact old display name","new":"new display name"}} with the actual file and names. Never rewrite the code for a display-only rename.')


if __name__=='__main__':
    bridge()
