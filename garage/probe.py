"""Run the selected Python entry point, reporting calls on a separate pipe."""
import json
import math
import dis
from itertools import count
import os
import runpy
import sys
import threading
import time
from pathlib import Path

fd = int(sys.argv[1])
os.set_inheritable(fd, False)
root = os.getcwd() + os.sep
with os.fdopen(int(sys.argv[2])) as manifest:
    config=json.load(manifest)
    paths = {root+p:p for p in config['paths']}
    operations={k:{op['line']:op for op in ops} for k,ops in config['ops'].items()}
    detailed=config['values']
sys.argv = sys.argv[3:]
sys.path[0] = os.path.dirname(sys.argv[0])
start = time.monotonic()
lock = threading.Lock()


def identify(frame):
    if frame is None:
        return None
    code = frame.f_code
    path = paths.get(code.co_filename)
    if path and not code.co_name.startswith('<'):
        return path+'#'+code.co_qualname.replace('.<locals>.','.')


def receipt(frame, number):
    """Only summarize a successful Inhabyt log insert from this exact process."""
    kind = frame.f_locals.get('kind')
    data = frame.f_locals.get('data')
    if not isinstance(data,dict) or type(number) is not int:
        return
    meta = dict(id=number, event=kind)
    for key in ('model','stage','verdict','tool','owner','error','turn','call','channel','device',
                'omitted','temperature','seconds','generated','prompt','source'):
        if isinstance(data.get(key),(str,int,float,bool)):
            meta[key] = data[key]
    if detailed:
        for key in ('arguments','value','messages','message'):
            if key in data:
                meta[key]=snapshot(data[key])
    if kind=='retrieval':
        rows = data.get('candidates',[])
        meta.update(rows=rows,skills=data.get('skills',{}),candidates=len(rows), selected=sum(bool(r.get('selected')) for r in rows),
                    role='speaker' if data.get('speaker') else 'worker', active=data.get('active',[]))
    elif kind=='tone_decision':
        meta.update(choices={k:v.get('choice') for k,v in data.get('answers',{}).items()})
    elif kind=='evidence_check':
        meta.update(probabilities=data.get('probabilities',{}))
    elif kind=='memory_search':
        meta.update(candidates=data.get('candidates'),selected=len(data.get('sources',[])))
    elif kind=='branch':
        route = data.get('route') or {}
        meta.update(skill=route.get('skill'),score=route.get('score'),parent=data.get('parent'))
    elif kind=='skill':
        meta.update(skill=data.get('name'),tools=data.get('tools'))
    elif kind=='input':
        if detailed:
            meta['systemPrompts']=[m.get('content') for m in data.get('messages',[]) if m.get('role')=='system']
        budget = data.get('budget',{})
        meta.update(available=[t['function']['name'] for t in data.get('tools',[])],
                    messages=len(data.get('messages',[])),
                    budget={k:v for k,v in budget.items() if k in ('limit','unit','rag','reserve','recent_pairs','retrieved')})
    elif kind=='output':
        message = data.get('message',{})
        meta.update(requested=[c['function']['name'] for c in message.get('tool_calls',[])],
                    characters=len(message.get('content') or ''))
    elif kind not in ('user','call','result','answer','interrupted','incomplete','speaker_template',
                      'persona_error','evidence_error','shortcut_unavailable'):
        return
    return meta


def record(frame, target, kind, **extra):
    caller = frame.f_back
    with lock:
        row = dict(a=identify(caller), b=target, line=caller.f_lineno if caller else None,
                   ms=round((time.monotonic()-start)*1000,2), thread=threading.get_ident(), kind=kind, **extra)
        try:
            raw=memoryview((json.dumps(row,allow_nan=False)+'\n').encode())
            while raw:
                raw=raw[os.write(fd,raw):]
        except (ValueError,TypeError,RecursionError,OverflowError):
            os.write(fd,b'{"kind":"gap"}\n')
        except BrokenPipeError:
            sys.settrace(None)


def snapshot(value, seen=()):
    """Never invoke agent-defined repr, iterators or properties."""
    t=type(value)
    if value is None or t in (bool,int) or (t is float and math.isfinite(value)):
        return value
    if t is str and detailed:
        return value
    if t in (str,bytes,list,tuple,set,frozenset,dict):
        if detailed and t in (list,tuple,dict) and id(value) not in seen:
            trail=(*seen,id(value))
            if t is not dict:
                return [snapshot(x,trail) for x in value]
            if all(type(k) is str for k in value):
                return {k:snapshot(v,trail) for k,v in value.items()}
        return {'type':t.__name__,'length':len(value)}
    return {'type':t.__name__}


def capture(frame,names):
    data=frame.f_locals
    return {k:snapshot(data[k]) for k in names if k in data and k not in ('self','cls')}


ids=count(1)
active={}


def finish_line(frame,state,line=None):
    pending=state.get('pending')
    if not pending:
        return
    op,before=pending
    state.pop('pending')
    kind=op['kind']
    info=dict(at=op['line'],before=before)
    if kind=='decision':
        if line==op['yes']:
            info['route']='true'
        elif line and (line==op['no'] or (not op['no'] and (line>op['end'] or line<op['line']))):
            info['route']='false'
        else:
            info['route']='unresolved'
        info['next']=line
    else:
        after=capture(frame,op['names'])
        info['after']={k:v for k,v in after.items() if v!=before.get(k) or k not in before}
        if op.get('target') in after and op.get('title'):
            info['value']=after[op['target']]
    record(frame,state['key'],kind,span=state['id'],**info)


def local(frame,event,result):
    state=active[frame]
    target=state['key']
    if event=='line':
        line=frame.f_lineno
        # Comprehensions and multiline expressions can revisit their
        # opening line. Observe the completed statement once on exit.
        if state.get('pending'):
            op=state['pending'][0]
            if op['line']<=line<=op['through']:
                return
        finish_line(frame,state,line)
        op=state['ops'].get(line)
        if op:
            state['pending']=(op,capture(frame,op['names']))
    elif event=='exception':
        state.pop('pending',None)
        # Include the type only on exceptional exit. Messages may contain user data.
        state['errorType']=result[0].__name__
        state['errorLine']=frame.f_lineno
    elif event=='return':
        active.pop(frame)
        finish_line(frame,state)
        opcode=dis.opname[frame.f_code.co_code[frame.f_lasti]]
        kind='return' if opcode.startswith('RETURN') else 'yield' if opcode.startswith('YIELD') else 'unwind'
        error={'errorType':state['errorType'],'site':state['errorLine']} if kind=='unwind' and 'errorType' in state else {}
        record(frame,target,kind,span=state['id'],parent=state['parent'],**error,
               duration=round((time.monotonic()-state['start'])*1000,2),result=snapshot(result))
        if target=='agent.py#Agent.log' and kind=='return':
            try:
                meta=receipt(frame,result)
                if meta:
                    record(frame,identify(frame.f_back),'receipt',span=state['parent'],meta=meta)
            except (TypeError,KeyError,ValueError,AttributeError):
                record(frame,identify(frame.f_back),'receipt',meta=dict(event='unparsed'))
    return local


def read(frame,event,result):
    if event=='return' and isinstance(result,str):
        path=frame.f_locals['self']
        if path.name.lower() in ('skill.md','skills.md'):
            key=paths.get(str(path.absolute()))
            if key:
                record(frame,key,'read',span=active.get(frame.f_back,{}).get('id'))
    return read


def model_request(frame, path, body):
    """Observe a complete JSON body without reading streams or saving HTTP headers."""
    path=path.split('?',1)[0].rstrip('/')
    if not path.endswith(('/chat/completions','/completions','/responses','/messages',
                          '/api/chat','/api/generate',':generateContent',':streamGenerateContent')):
        return
    if type(body) in (bytes,bytearray):
        body=body.decode('utf-8')
    if type(body) is not str:
        return
    data=json.loads(body)
    if not isinstance(data,dict) or not any(key in data for key in ('messages','input','prompt','contents')):
        return
    owner=frame
    while owner and owner not in active:
        owner=owner.f_back
    state=active.get(owner,{})
    # The request site is structural. Only the opt-in recording stores the payload.
    contents={'body':body} if detailed else {}
    record(frame,state.get('key'),'model_request',span=state.get('id'),site=owner.f_lineno if owner else None,**contents)


def inspect_request(frame):
    # Look at the HTTP client boundary. No network calls, streams or retries of our own.
    module=frame.f_globals.get('__name__')
    args=frame.f_locals
    try:
        if module=='http.client' and frame.f_code.co_name=='endheaders':
            request_line=args['self']._buffer[0]
            if request_line.startswith(b'POST '):
                model_request(frame,request_line.split()[1].decode('ascii'),args['message_body'])
        elif module=='urllib3.connection' and frame.f_code.co_name=='request' and args['method']=='POST':
            model_request(frame,args['url'],args['body'])
        elif module=='httpx._client' and frame.f_code.co_name=='_send_single_request':
            # Async frames also receive a call event when resumed after an await.
            if frame.f_lasti>=0 and dis.opname[frame.f_code.co_code[frame.f_lasti]]=='RESUME' and frame.f_code.co_code[frame.f_lasti+1]!=0:
                return
            request=args['request']
            if request.method=='POST':
                model_request(frame,request.url.path,vars(request).get('_content'))
    except (AttributeError,TypeError,ValueError,IndexError,KeyError,RecursionError):
        # Unsupported client or body. Never interfere with the actual request.
        return


def observe(frame,event,result):
    if event!='call':
        return
    if frame.f_code.co_name in ('endheaders','request','_send_single_request'):
        inspect_request(frame)
    if frame.f_code is Path.read_text.__code__:
        frame.f_trace_lines=False
        return read
    target=identify(frame)
    if not target:
        return
    parent=active.get(frame.f_back,{}).get('id')
    span=next(ids)
    ops=operations.get(target,{})
    active[frame]=dict(id=span,parent=parent,key=target,start=time.monotonic(),ops=ops)
    frame.f_trace_lines=bool(ops)
    record(frame,target,'call',span=span,parent=parent,inputs=capture(frame,frame.f_locals))
    return local


threading.settrace(observe)
sys.settrace(observe)
try:
    runpy.run_path(sys.argv[0], run_name='__main__')
finally:
    sys.settrace(None)
    threading.settrace(None)
