"""Portable operations for VybSpace designs. No imports from the app are required."""
import ast
from collections import Counter
import json
import math
import operator
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def number(value):
    n = float(value)
    if not math.isfinite(n):
        raise ValueError('Use finite numbers.')
    return n


def calculate(expression, values):
    """Interpret a numeric expression. Never run user code or access attributes."""
    binary = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
              ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: math.pow}
    comparisons = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
                   ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}
    functions = {'min': min, 'max': max, 'abs': abs, 'sqrt': math.sqrt, 'log': math.log}

    def value(node):
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise ValueError('Missing value for ' + node.id)
            return number(values[node.id])
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return number(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in binary:
            return number(binary[type(node.op)](value(node.left), value(node.right)))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return (-1 if isinstance(node.op, ast.USub) else 1) * value(node.operand)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in comparisons:
            return comparisons[type(node.ops[0])](value(node.left), value(node.comparators[0]))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            if node.func.id in functions:
                return number(functions[node.func.id](*(value(arg) for arg in node.args)))
        raise ValueError('Use numbers, field names, arithmetic, comparisons, min, max, abs, log or sqrt.')

    try:
        normalized = expression.replace('≥', '>=').replace('≤', '<=').replace('−', '-')
        return value(ast.parse(normalized.strip(), mode='eval').body)
    except SyntaxError as exc:
        raise ValueError('Check the formula near column ' + str(exc.offset)) from exc


def terms(text):
    return Counter(re.findall(r'\w+', text.casefold()))


# vyb: formula | Rank documents | Compare the request with each document and apply the configured scoring formula.
def rank(config, query, documents):
    if isinstance(documents, str):
        documents = [line.strip() for line in documents.splitlines() if line.strip()]
    if not isinstance(documents, list) or not documents:
        raise ValueError('Enter at least one reference document.')
    rows = []
    for row in documents:
        if isinstance(row, str):
            prefix, divider, text = row.partition('|')
            row = {'text': text.strip(), 'weight': number(prefix)} if divider and re.fullmatch(r'\s*[\d.]+\s*', prefix) else {'text': row}
        if not isinstance(row, dict) or not isinstance(row.get('text'), str):
            raise ValueError('Each document needs text.')
        rows.append((row, terms(row['text'])))
    q = terms(query)
    if not q:
        raise ValueError('Enter a search query.')
    n = len(rows)
    frequency = Counter(word for _, doc in rows for word in doc)
    avgdl = sum(sum(doc.values()) for _, doc in rows) / n
    if not avgdl:
        raise ValueError('The documents contain no words.')
    k1, b = number(config.get('k1', 1.2)), number(config.get('b', 0.75))
    if k1 < 0 or not 0 <= b <= 1:
        raise ValueError('Use k1 ≥ 0 and b between 0 and 1.')
    minimum = number(config['minimum'])
    boost = number(config['boost'])

    def vector(counts):
        return {word: count * (1 + math.log((1 + n) / (1 + frequency[word]))) for word, count in counts.items()}

    def norm(v):
        return math.sqrt(sum(x*x for x in v.values()))

    qv = vector(q)
    qnorm = norm(qv)
    ranked, evidence = [], []
    for row, doc in rows:
        length = sum(doc.values())
        matches = [word for word in q if word in doc]
        if config['kind'] == 'bm25':
            contributions = {}
            for word in matches:
                tf, df = doc[word], frequency[word]
                idf = math.log(1 + (n - df + .5) / (df + .5))
                contributions[word] = q[word] * idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / avgdl))
        else:
            dv = vector(doc)
            denominator = qnorm * norm(dv)
            contributions = {word: qv[word] * dv[word] / denominator for word in matches}
        base = sum(contributions.values())
        weight = number(row.get('weight', 1))
        # vyb: formula | Adjust score | Apply the saved expression to the raw relevance score.
        score = calculate(config['expression'], dict(score=base, weight=weight, boost=boost, length=length, avgdl=avgdl, matches=len(matches)))
        if type(score) is bool:
            raise ValueError('A ranking formula must return a number.')
        kept = bool(matches) and score >= minimum
        evidence.append(dict(text=row['text'], terms=contributions, base=base, weight=weight, boost=boost,
                             length=length, avgdl=avgdl, matches=len(matches), formula=config['expression'],
                             score=score, minimum=minimum, kept=kept))
        # vyb: decision | Keep document | Did it match a word and meet the minimum score?
        if kept:
            ranked.append({**row, 'score': score})
    return sorted(ranked, key=lambda row: row['score'], reverse=True), evidence


# vyb: model | Ask a local model | Send the configured instructions and input to Ollama.
def chat(model, instructions, text):
    if not model or model.endswith(':cloud'):
        raise ValueError('Select a local Ollama model.')
    body = dict(model=model, messages=[dict(role='system', content=instructions), dict(role='user', content=text)],
                stream=False, think=False, truncate=False)
    request = Request('http://127.0.0.1:11434/api/chat', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    try:
        with urlopen(request) as response:
            result = json.load(response)
    except HTTPError as exc:
        raise ValueError(exc.read().decode(errors='replace')) from exc
    if not result.get('done') or result.get('done_reason') == 'length' or not result['message']['content'].strip():
        raise ValueError('The model did not return a complete answer.')
    return result['message']['content']


# vyb: engine | Run operation | Transform one field using the settings saved with a step or connection.
def apply(config, data):
    kind, source = config['kind'], config['source']
    evidence = None
    if kind == 'formula':
        result = calculate(config['expression'], data)
    elif kind == 'template':
        def insert(match):
            value = data[match[1]]
            return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

        result = re.sub(r'\{([^{}]+)\}', insert, config['text'])
    else:
        text = data[source]
        if kind in ('bm25', 'tfidf'):
            docs = data[config['documentField']] if config.get('documentField') else config['documents']
            result, evidence = rank(config, text, docs)
        elif kind == 'filter':
            if not isinstance(text, list):
                raise ValueError('Pass a list of results with scores.')
            result = [row for row in text if number(row['score']) >= number(config['minimum'])]
        elif not isinstance(text, str):
            raise ValueError('Pass text in ' + source)
        elif kind == 'model':
            result = chat(config['model'], config['text'], text)
        elif kind == 'replace':
            if not config['find']:
                raise ValueError('Enter text to find.')
            result = text.replace(config['find'], config['text'])
        elif kind == 'count':
            result = len(text.split())
        elif kind in ('upper', 'lower', 'trim'):
            result = {'upper': str.upper, 'lower': str.lower, 'trim': str.strip}[kind](text)
        else:
            raise ValueError('Unknown operation.')
    return dict(value=result, evidence=evidence)
