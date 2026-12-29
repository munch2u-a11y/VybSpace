"""Bridge one native Codex Plan turn to the garage's line-oriented chat."""
import json
import os
import subprocess
import sys
from builders import reader_args


def emit(kind,**fields):
    print(json.dumps(dict(type=kind,**fields)),flush=True)


def send(**payload):
    rpc.stdin.write(json.dumps(payload)+'\n')
    rpc.stdin.flush()


def events():
    for line in rpc.stdout:
        event=json.loads(line)
        method=event.get('method')
        params=event.get('params',{})
        if method and 'id' in event:
            if method=='item/tool/requestUserInput':
                emit('questions',questions=params['questions'])
                reply=json.loads(input())
                send(id=event['id'],result={'answers':reply['answers']})
            else:
                send(id=event['id'],error=dict(code=-32601,message='Unavailable in read-only planning'))
        elif method=='item/completed':
            item=params['item']
            if item['type'] in ('plan','agentMessage') and item.get('text'):
                emit('item.completed',item=dict(type='agent_message',text=item['text']))
            elif item['type']=='commandExecution':
                emit('item.completed',item=dict(type='command_execution',command=item['command'],exit_code=item.get('exitCode')))
        elif method=='turn/completed':
            turn=params['turn']
            if turn['status']!='completed':
                raise RuntimeError((turn.get('error') or {}).get('message') or turn['status'])
            return
        elif not method and 'id' in event:
            if event.get('error'):
                raise RuntimeError(event['error']['message'])
            yield event['result']
    raise RuntimeError('Codex disconnected before the turn completed.')


def plan():
    data=json.loads(input())
    messages=events()
    send(id=1,method='initialize',params=dict(clientInfo=dict(name='vybspace',version='1.0'),
                                              capabilities=dict(experimentalApi=True)))
    next(messages)
    send(method='initialized',params={})
    params=dict(cwd=os.getcwd(),sandbox='read-only',approvalPolicy='never')
    if data.get('session'):
        params['threadId']=data['session']
    send(id=2,method='thread/resume' if data.get('session') else 'thread/start',params=params)
    thread=next(messages)
    key=thread['thread']['id']
    emit('thread.started',thread_id=key)
    settings=dict(model=thread['model'],reasoning_effort=thread.get('reasoningEffort'),developer_instructions=None)
    send(id=3,method='turn/start',params=dict(threadId=key,input=[dict(type='text',text=data['message'])],
                                               collaborationMode=dict(mode='plan',settings=settings)))
    for _ in messages:
        pass


rpc=subprocess.Popen(['codex',*reader_args(os.environ.get('VYB_BLUEPRINT')),'app-server','--listen','stdio://'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
    plan()
except Exception as exc:
    emit('error',message=str(exc))
    sys.exit(1)
finally:
    rpc.stdin.close()
    if rpc.poll() is None:
        rpc.terminate()
    rpc.wait()
