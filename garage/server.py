"""Loopback garage for the selected working tree and locally created agents."""
import argparse
import records
import reader
import tempfile
import builders
import behaviors
from content import content
from designs import designs
import json
import importlib.metadata
import re
import shutil
import mimetypes
import os
import queue
import signal
import subprocess
import sys
import threading
from urllib.request import urlopen
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from indexer import inventory, index

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('workspace', nargs='?', type=Path, default=builders.FINCH)
parser.add_argument('--entry', help='Workspace Python script. Defaults to app.py or main.py')
parser.add_argument('--python', help='Interpreter path. Defaults to the project virtual environment')
parser.add_argument('--arg', action='append', help='One script argument. Use {prompt} to place the message.')
parser.add_argument('--habitus', type=Path, help='Read-only Habitus source checkout for the parts library')
parser.add_argument('--builder',action='append',help='Register a trusted CLI as Name=command [args]. Reads stdin unless {prompt} is supplied.')
parser.add_argument('--port', type=int, default=4781)
args = parser.parse_args()
cli=builders.commands(args.builder)
root = args.workspace.expanduser().resolve(strict=True)
if not root.is_dir():
    parser.error('Expected a workspace directory')
entry = args.entry or ('app.py' if (root/'app.py').exists() else 'main.py')
python = args.python or next((str(root/d/'bin/python') for d in ('.venv','venv')
                              if (root/d/'bin/python').is_file()), sys.executable)
params = args.arg or (['--','{prompt}'] if (root/'inhabyt').exists() else ['{prompt}'])
origin = f'http://127.0.0.1:{args.port}'
habitus = (args.habitus or (HERE.parents[1] if root==builders.FINCH else root.parent)/'habitus-ai').expanduser().resolve()
library = habitus/'src'
if not (library/'habitus_ai/pipeline.py').is_file() or habitus==root or library.is_symlink():
    library = None
default_root = root
agents = HERE.parent/'agents'
workspaces = {}
jobs = {}
linked_projects={}
for project in (builders.FINCH,HERE.parents[1]/'Inhabyt'):
    if project!=default_root and (project/'app.py').is_file() and project.resolve()==project:
        linked_projects['@'+project.name]=project



def workspace(name):
    if not name:
        return default_root
    if isinstance(name,str) and name in linked_projects:
        return linked_projects[name]
    if not isinstance(name,str) or not re.fullmatch(r'[\w][\w .-]*',name) or name.strip()!=name:
        raise ValueError('Use a name beginning with a letter or number and no path separators.')
    path = agents/name
    if path.resolve()!=path:
        raise ValueError('Linked folders are unavailable.')
    return path


def projects():
    return [p.name for p in sorted(agents.iterdir()) if p.is_dir() and not p.is_symlink()
            and not p.name.startswith('.') and (p/'app.py').is_file()] if agents.is_dir() and not agents.is_symlink() else []


def create_agent(data):
    directory = workspace(data['name'])
    basic=data.get('template')=='starter'
    if not data['name'] or directory==default_root or not data['model'] or not (basic or data['role'].strip()):
        raise ValueError('Enter a name, a local model and instructions for a custom agent.')
    if directory.exists():
        raise ValueError('An agent with this name already exists. Choose another name.')
    program=(HERE/('basic.py' if basic else 'starter.py')).read_text()
    if not basic:
        program=program.replace('INSTRUCTIONS = None','INSTRUCTIONS = '+repr(data['role']),1)
    program=program.replace('MODEL = None','MODEL = '+repr(data['model']),1)
    directory.mkdir(mode=0o700,parents=True,exist_ok=False)
    try:
        if basic:
            shutil.copyfile(builders.TOOLS,directory/'workbench.py')
            (directory/'SKILL.md').touch()
        with (directory/'app.py').open('x') as handle:
            handle.write(program)
    except OSError:
        shutil.rmtree(directory,ignore_errors=True)
        raise
    return dict(project=directory.name)

lock = threading.Lock()

def clone(root, graph, name):
    dest = workspace(name)
    if not name or dest.exists() or graph['entry']!='app.py':
        raise ValueError('Use a new folder name. Cloning requires app.py.')
    dest.mkdir(mode=0o700,parents=True)
    for path in graph['files']:
        if path.startswith('@habitus/') or not (path.endswith('.py') or Path(path).name.lower() in ('skill.md','skills.md','requirements.txt')):
            continue
        if (root/path).resolve()!=root/path:
            raise ValueError('Source path changed during copy.')
        target = dest/path
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root/path,target)
    with records.connect() as con:
        con.execute('INSERT INTO clones VALUES(?,?,?,?)',(str(dest),str(root),graph['python'],json.dumps(graph['params'])))
    return dict(project=dest.name)



def dependencies(root,python):
    def normal(name):
        return re.sub(r"[-_.]+","-",name.lower())
    sites = list(Path(python).parent.parent.glob('lib/python*/site-packages'))
    installed = {normal(d.name):d.version for d in importlib.metadata.distributions(path=sites) if d.name}
    requirements = root/'requirements.txt'
    packages = []
    if requirements.is_file() and not requirements.is_symlink():
        for line in requirements.read_text(errors='replace').splitlines():
            name = re.match(r'[a-zA-Z0-9_.-]+',line.strip())
            if name and not name[0].startswith('-'):
                packages.append(dict(name=name[0],version=installed.get(normal(name[0]))))
    command = root/'node_modules/.bin/n8n'
    return dict(packages=packages, n8n=str(command) if command.is_file() else shutil.which('n8n'),
                habitus=str(habitus) if library else None)


def scan(root, force=False):
    snapshot,graph = workspaces.get(root,({},{}))
    local = root==default_root
    interpreter = python if local else str(root/'.venv/bin/python') if (root/'.venv/bin/python').is_file() else sys.executable
    if not local and (root/'inhabyt').is_file():
        interpreter=next((str(root/d/'bin/python') for d in ('.venv','venv') if (root/d/'bin/python').is_file()),interpreter)
    files = inventory(root)
    linked = inventory(library) if library else {}
    state = {**files, **{'@habitus/'+k:v for k,v in linked.items()}}
    if state != snapshot or not graph:
        with records.connect() as con:
            copied = con.execute('SELECT origin,interpreter,params FROM clones WHERE root=?',(str(root),)).fetchone()
        if copied and not local:
            interpreter = copied[1]
        revision = graph.get('revision',0)+1
        graph = dict(index(root,files), root=str(root), entry=entry if local else 'app.py', python=interpreter,
                     params=params if local else json.loads(copied[2]) if copied else ['--','{prompt}'] if (root/'inhabyt').is_file() else ['{prompt}'], default=default_root.name,
                     fingerprint=records.fingerprint(root,files), cloned=bool(copied),
                     revision=revision,dependencies=dependencies(root,interpreter))
        if linked:
            ref = index(library,linked)
            for key,node in ref['nodes'].items():
                graph['nodes']['@habitus/'+key] = dict(node,path='@habitus/'+node['path'],library='Habitus')
            for edge in ref['edges']:
                graph['edges'].append(dict(edge,a='@habitus/'+edge['a'],b='@habitus/'+edge['b']))
            graph['errors'].extend(ref['errors'])
            graph['files'].extend('@habitus/'+path for path in ref['files'])
        workspaces[root] = (state,graph)
    elif force:
        graph['dependencies']=dependencies(root,interpreter)
    return graph


def launch(data, graph, blueprint=None):
    root,entry,python,params = Path(graph['root']),graph['entry'],graph['python'],graph['params']
    files = [p for p in graph['files'] if not p.startswith('@habitus/')]
    message = data['message']
    if not isinstance(message,str) or not message.strip():
        raise ValueError('Enter a message.')
    options = dict(cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.PIPE,
                   start_new_session=True, text=True, encoding='utf-8', errors='replace')
    if data['mode']=='codex':
        choice=data.get('builder','codex')
        if choice!='codex':
            source=None
            if choice.startswith('project:'):
                name=choice[len('project:'):]
                if name not in projects() and not (name=='' and default_root!=builders.FINCH):
                    raise ValueError('This builder workspace is unavailable.')
                source=scan(workspace(name))
            return builders.start(options,graph,data,source,cli,blueprint)
        options['env']=dict(os.environ,VYB_WORKSPACE=str(root),VYB_MODE='plan' if data.get('plan') else 'edit',
                            VYB_PYTHON=python,VYB_TOOLS=str(builders.TOOLS),**builders.reader_env(blueprint))
        if data.get('plan'):
            child=subprocess.Popen([sys.executable,'-B',str(HERE/'plan.py')],**options)
            child.stdin.write(json.dumps(dict(session=data.get('session'),message=message))+'\n')
            child.stdin.flush()
            return child,None
        cmd = ['codex',*builders.reader_args(blueprint),'exec','--sandbox','workspace-write','--skip-git-repo-check','--json']
        if data.get('session'):
            import uuid
            cmd += ['resume',str(uuid.UUID(data['session']))]
        child = subprocess.Popen(cmd+['-'], **options)
        child.stdin.write(message)
        child.stdin.close()
        return child, None
    if data['mode']!='pulse':
        raise ValueError('Unknown mode.')
    if entry not in files or not entry.endswith('.py'):
        raise ValueError('No indexed Python entry. Start the garage with --entry script.py.')
    if graph['cloned'] or graph.get('starter'):
        options['env']=os.environ.copy()
        if graph['cloned']:
            options['env']['INHABYT_DATA']=str(root/'data')
        if graph.get('starter'):
            options['env'].pop('VYB_FINCH',None)
            options['env'].update(VYB_MODE='plan',VYB_WORKSPACE=str(root))
    trace, writer = os.pipe()
    reader, manifest = os.pipe()
    try:
        cmd = [python,'-u','-B',str(HERE/'probe.py'),str(writer),str(reader),str(root/entry)]
        cmd.extend(a.replace('{prompt}',message) for a in params)
        child = subprocess.Popen(cmd,pass_fds=(reader,writer),**options)
    except Exception:
        os.close(trace)
        os.close(manifest)
        raise
    finally:
        os.close(writer)
        os.close(reader)
    with os.fdopen(manifest,'w') as out:
        json.dump(dict(paths=files,values=bool(data.get('values')),
                       ops={k:n['ops'] for k,n in graph['nodes'].items() if not n.get('library') and n.get('ops')}),out)
    if not any('{prompt}' in a for a in params):
        child.stdin.write(message+'\n')
    child.stdin.close()
    return child, os.fdopen(trace)


def stream(child, trace):
    events = queue.Queue()
    def drain(source, channel):
        try:
            with source:
                for line in source:
                    events.put((channel,line))
        finally:
            events.put(None)
    pipes = [(child.stdout,'out'),(child.stderr,'err')]
    if trace:
        pipes.append((trace,'trace'))
    for pipe, channel in pipes:
        threading.Thread(target=drain,args=(pipe,channel),daemon=True).start()
    remaining = len(pipes)
    while remaining:
        event = events.get()
        if event is None:
            remaining -= 1
        else:
            yield event
    yield 'exit',child.wait()


def control(child, action):
    if child.poll() is None:
        try:
            if action=='stop':
                os.killpg(child.pid,signal.SIGCONT)
            os.killpg(child.pid,{'pause':signal.SIGSTOP,'resume':signal.SIGCONT,'stop':signal.SIGTERM}[action])
        except ProcessLookupError:
            pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def headers_for(self, mime, size=None):
        self.send_response(200)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if size is not None:
            self.send_header('Content-Length',str(size))
        self.end_headers()

    def reply(self, value, mime='application/json'):
        raw = value if isinstance(value,bytes) else json.dumps(value).encode()
        self.headers_for(mime,len(raw))
        self.wfile.write(raw)

    def do_GET(self):
        if self.headers.get('Host') != origin[7:]:
            return self.send_error(403)
        target = self.path.split('?')[0]
        if target not in ('/','/board.js','/design.js','/components.js','/lab.js','/guidance.js','/meaning.js','/style.css'):
            return self.send_error(404)
        file = HERE/('index.html' if target=='/' else target[1:])
        self.reply(file.read_bytes(),mimetypes.guess_type(file)[0])

    def do_POST(self):
        if (self.headers.get('Host') != origin[7:] or self.headers.get('Origin') != origin
                or self.headers.get('Content-Type')!='application/json'):
            return self.send_error(403)
        attachment=None
        try:
            data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            if self.path=='/builders':
                items=[dict(id='finch',name='Finch',group='Tutorial',hint='Local Ollama builder · Inspect, edit and test the open workspace.')]
                if shutil.which('codex'):
                    items.append(dict(id='codex',name='Codex',group='Coding agents',hint='Uses your signed-in Codex account and native tools.'))
                for name in cli:
                    items.append(dict(id='cli:'+name,name=name,group='Coding agents',hint='Uses this CLI and its configured provider.'))
                names=projects()
                if default_root!=builders.FINCH:
                    names.insert(0,'')
                for name in names:
                    items.append(dict(id='project:'+name,name=name or default_root.name,group='My agents',hint='Runs this agent’s real entry point in the target folder. Tool use depends on its instructions and model.'))
                return self.reply(dict(items=items,tools=str(builders.TOOLS),tutorial='' if default_root==builders.FINCH else '@Finch'))
            if self.path=='/projects':
                with lock:
                    active={('' if root==default_root else '@'+root.name if root in linked_projects.values() else root.name):run for root,(_,run) in jobs.items()}
                return self.reply(dict(projects=[*linked_projects,*projects()],folder=str(agents),active=active))
            if self.path=='/models':
                with urlopen('http://127.0.0.1:11434/api/tags') as res:
                    return self.reply(dict(models=[m['name'] for m in json.load(res)['models']]))
            if self.path=='/create':
                return self.reply(create_agent(data))
            root = workspace(data.get('project'))
            if not root.is_dir():
                raise ValueError('Workspace no longer exists.')
            if self.path=='/behavior':
                try:
                    return self.reply(behaviors.apply(data['config'], data['input']))
                except (ArithmeticError, AttributeError, RecursionError, IndexError) as exc:
                    raise ValueError(str(exc)) from exc
            if self.path=='/mcp-config':
                reader.connected(root, data['id'])
                args = ['-B', str(HERE/'reader.py'), '--mcp', '--workspace', str(root), data['id']]
                return self.reply(dict(mcpServers={'vybspace': dict(command=sys.executable, args=args)}))
            if self.path=='/reader-check':
                return self.reply(reader.check(root,data['blueprint']))
            if self.path=='/components':
                return self.reply(dict(**records.components(data),runtime=str(HERE/'behaviors.py')))
            if self.path=='/designs':
                return self.reply(designs(root,data))
            if self.path=='/answer':
                with lock:
                    job=jobs.get(root)
                    if not job or job[1] or job[0].stdin.closed:
                        raise ValueError('No planning turn is waiting.')
                    job[0].stdin.write(json.dumps(dict(answers=data['answers']))+'\n')
                    job[0].stdin.flush()
                return self.reply({})
            if self.path in ('/pause','/resume','/stop'):
                with lock:
                    job = jobs.get(root)
                    if not job or job[1]!=data.get('run'):
                        raise ValueError('This turn is no longer active.')
                    child, run = job
                    action = self.path[1:]
                    control(child,action)
                    if run and action!='stop' and child.poll() is None:
                        records.status(run,'paused' if action=='pause' else 'running')
                return self.reply({})
            if self.path=='/history':
                return self.reply(records.runs(root))
            if self.path=='/recording':
                return self.reply(records.read(root,data['run'],data.get('after',-1)))
            if self.path=='/discard':
                with lock:
                    if root in jobs and jobs[root][1]==data['run']:
                        raise ValueError('Stop this pulse first.')
                    records.discard(root,data['run'])
                return self.reply({})
            if self.path=='/file':
                path = data['path']
                full = library/path[9:] if library and path.startswith('@habitus/') else root/path
                if path not in workspaces.get(root,({},))[0] or full.resolve()!=full or not full.is_file():
                    return self.send_error(404)
                return self.reply(dict(source=full.read_text(errors='replace')))
            with lock:
                current = scan(root,data.get('rescan'))
            if self.path=='/content':
                with lock:
                    if 'text' in data and root in jobs:
                        raise ValueError('Wait until this workspace finishes its turn.')
                    return self.reply(content(root,current,data))
            if self.path=='/map':
                return self.reply({} if data.get('revision')==current['revision'] and data.get('fingerprint')==current['fingerprint'] else current)
            if self.path=='/clone':
                return self.reply(clone(root,current,data['name']))
            if self.path!='/run':
                return self.send_error(404)
            with lock:
                if root in jobs:
                    return self.reply(dict(error='This workspace is busy. Open Recordings to inspect an active pulse.'))
                if current['revision'] != data.get('revision') or current['fingerprint']!=data.get('fingerprint'):
                    return self.reply(dict(error='Source changed. Review the refreshed board and send again.'))
                run = records.begin(current,data) if data['mode']=='pulse' else None
                if not run:
                    before=builders.snapshot(root,current['files'])
                try:
                    path=None
                    if data['mode']=='codex' and data.get('blueprint'):
                        attachment=tempfile.TemporaryDirectory(prefix='builder-',dir=records.folder)
                        path=Path(attachment.name)/'design.json'
                        path.write_text(json.dumps(dict(root=str(root),blueprint=data['blueprint'])))
                    child, trace = launch(data,current,path)
                except Exception:
                    if run:
                        records.status(run,'launch failed')
                    raise
                jobs[root]=(child,run)
            try:
                events=stream(child,trace)
                connected=True
                if run:
                    events=records.record(run,events)
                try:
                    self.headers_for('application/x-ndjson')
                    self.wfile.write((json.dumps(['recording',run])+'\n').encode())
                except OSError:
                    connected=False
                for event in events:
                    if connected and not run and event[0]=='exit':
                        after=builders.snapshot(root,inventory(root))
                        report=list(builders.changes(before,after))
                        self.wfile.write((json.dumps(['changes',report])+'\n').encode())
                        if path:
                            audit=reader.check(root,data['blueprint'])
                            self.wfile.write((json.dumps(['reader',audit])+'\n').encode())
                    if connected:
                        try:
                            self.wfile.write((json.dumps(event)+'\n').encode())
                        except OSError:
                            connected=False
                    if not connected and not run:
                        break
            finally:
                control(child,'stop')
                with lock:
                    jobs.pop(root,None)
        except (BrokenPipeError,ConnectionResetError):
            pass
        except (OSError,ValueError,KeyError,TypeError) as exc:
            self.reply(dict(error=str(exc)))
        finally:
            if attachment:
                attachment.cleanup()


def open_server():
    server = ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    with records.connect() as con:
        owned=[str(default_root),*map(str,linked_projects.values()),*[str(agents/name) for name in projects()]]
        con.executemany("UPDATE runs SET status='interrupted' WHERE workspace=? AND status IN ('paused','running')",[(r,) for r in owned])
    print(f'VybSpace · {root} · {origin}',flush=True)
    return server


def stop_jobs():
    with lock:
        for child,run in jobs.values():
            control(child,'stop')


if __name__ == '__main__':
    with open_server() as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop_jobs()
