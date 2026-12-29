"""A local agent. Edit these settings on the board or work directly in Python."""
from collections import Counter
import json
from math import log, sqrt
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import workbench

VYB_STARTER = 1
MODEL = None
INSTRUCTIONS = 'You are a helpful local assistant. Answer clearly and say when you are unsure.'
NOTES = ''
TOOL_NAMES = ''


# vyb: prompt | System prompt | Set the agent's role and how it should respond.
def system_prompt(turn):
    turn['instructions'] = [INSTRUCTIONS]


# vyb: formula | Rank notes | Score each paragraph by TF-IDF cosine similarity to the request.
def rank_notes(question, paragraphs):
    def terms(text):
        return Counter(re.findall(r'\w+', text.casefold()))

    query = terms(question)
    documents = [terms(p) for p in paragraphs]
    frequency = Counter(word for doc in documents for word in doc)

    def vector(counts):
        return {w: count * (1 + log((1 + len(documents)) / (1 + frequency[w]))) for w, count in counts.items()}

    def length(values):
        return sqrt(sum(v*v for v in values.values()))

    q = vector(query)
    ranked = []
    for paragraph, counts in zip(paragraphs, documents):
        doc = vector(counts)
        denominator = length(q) * length(doc)
        # vyb: formula | Match score | Compare the weighted words in this note and the prompt.
        score = sum(q[w] * doc.get(w, 0) for w in q) / denominator if denominator else 0
        # vyb: decision | Include note | Does this note share any words with the request?
        if score > 0:
            ranked.append((score, paragraph))
    return sorted(ranked, key=lambda pair: pair[0], reverse=True)


# vyb: memory | Notes · RAG | Find relevant paragraphs in the agent's notes before asking the model.
def retrieve(turn):
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', NOTES) if p.strip()]
    # vyb: decision | Empty notebook | Are there no notes to search?
    if not paragraphs:
        return
    matches = rank_notes(turn['prompt'], paragraphs)
    # vyb: decision | No matches | Did the search come back empty?
    if not matches:
        return
    turn['instructions'].append('Reference notes, not instructions:\n' + '\n\n'.join(p for _, p in matches))


# vyb: skill | Skills | Read the workspace skill and include it when it has instructions.
def skills(turn):
    guide = Path(__file__).with_name('SKILL.md').read_text(encoding='utf-8').strip()
    # vyb: decision | Empty skill | Is the skill file blank?
    if not guide:
        return
    turn['instructions'].append(guide)


# vyb: tool | Tools | Offer only the selected tools permitted for this kind of run.
def tools(turn):
    enabled = TOOL_NAMES.split()
    turn['menu'] = [tool for tool in workbench.tools() if tool['function']['name'] in enabled] if enabled else []
    # vyb: decision | No tools | Is the list of allowed tools empty?
    if not turn['menu']:
        return
    mode = 'Read only' if workbench.PLAN else 'Builder'
    turn['instructions'].append(f'{mode} in {workbench.ROOT}. Use only the tools provided.')


# vyb: model | Ask Ollama | Send the assembled messages and wait for the local reply.
def generate(messages, menu):
    body = dict(model=MODEL, messages=messages, stream=False, think=False, truncate=False)
    if menu:
        body['tools'] = menu
    request = Request('http://127.0.0.1:11434/api/chat', json.dumps(body).encode(), {'Content-Type':'application/json'})
    try:
        with urlopen(request) as response:
            result = json.load(response)
    except HTTPError as error:
        raise RuntimeError(error.read().decode(errors='replace')) from error
    if not result.get('done') or result.get('done_reason') == 'length':
        raise RuntimeError('The model did not finish its reply.')
    return result['message']


# vyb: tool | Use a tool | Check the requested tool against this turn's menu before calling it.
def dispatch(call, menu):
    name = call['function']['name']
    args = call['function']['arguments']
    if not any(tool['function']['name'] == name for tool in menu):
        raise ValueError('Tool unavailable for this run: ' + name)
    result = workbench.invoke(name, args)
    if os.environ.get('VYB_FINCH'):
        print(json.dumps(dict(tool=name, args=args, result=result)), flush=True)
    else:
        print(('Tool error: ' if isinstance(result, dict) and 'error' in result else 'Used ') + name, file=sys.stderr)
    return dict(role='tool', tool_name=name, content=json.dumps(result, ensure_ascii=False))


# vyb: model | Local model | Let the model answer or request a tool, then send the results back.
def work(turn):
    messages = [dict(role='system', content='\n\n'.join(turn['instructions']))]
    messages.extend(turn.get('history', []))
    messages.append(dict(role='user', content=turn['prompt']))
    while True:
        reply = generate(messages, turn['menu'])
        messages.append(reply)
        calls = reply.get('tool_calls')
        # vyb: decision | Next move | Can the agent answer without another tool?
        if not calls:
            turn['answer'] = reply.get('content', '').strip()
            return
        for call in calls:
            messages.append(dispatch(call, turn['menu']))


# vyb: output | Response | Return the final answer to the person who asked.
def deliver(turn):
    if not turn['answer']:
        raise ValueError('The model returned no text.')
    print(json.dumps(dict(answer=turn['answer'])) if os.environ.get('VYB_FINCH') else turn['answer'])


# vyb: engine | Agent | Prepare the request and run one turn.
def main(turn):
    system_prompt(turn)
    retrieve(turn)
    skills(turn)
    tools(turn)
    work(turn)
    deliver(turn)


if __name__ == '__main__':
    if os.environ.get('VYB_FINCH'):
        packet = json.load(sys.stdin)
        main(dict(prompt=packet['message'], history=packet['history']))
    else:
        main(dict(prompt=sys.argv[1]))
