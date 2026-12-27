"""Single-turn local agent. The garage passes the entire prompt as one argument."""
import json
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

MODEL = None
INSTRUCTIONS = None


def build_context(prompt):
    """Combine the agent's instructions with this request."""
    return [{'role': 'system', 'content': INSTRUCTIONS}, {'role': 'user', 'content': prompt}]


def generate(messages):
    """Send context to the selected local Ollama model and wait for a complete response."""
    body = json.dumps(dict(model=MODEL, messages=messages, stream=False, think=False)).encode()
    request = Request('http://127.0.0.1:11434/api/chat', data=body, headers={'Content-Type':'application/json'})
    try:
        with urlopen(request) as response:
            result = json.load(response)
    except HTTPError as error:
        raise RuntimeError(error.read().decode(errors='replace')) from error
    if not result.get('done') or result.get('done_reason') == 'length':
        raise RuntimeError('The model did not complete its reply.')
    return result['message']['content']


def deliver(answer):
    """Send the model's answer to the terminal."""
    if not answer.strip():
        raise ValueError('The model returned no text.')
    print(answer)


def main(prompt):
    """Run a single request using the current instructions and local model."""
    messages = build_context(prompt)
    answer = generate(messages)
    deliver(answer)


if __name__ == '__main__':
    main(sys.argv[1])
