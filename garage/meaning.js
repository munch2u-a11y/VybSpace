// Only describe behavior we recognize. Unmapped operations remain in Technical details.
const rules = {
  'Agent.run_task':[
    [/^task = dict/, 'Prepare the user’s request'],
    [/^scope = /,'Choose which tools this lookup can use'],
    [/^prior = set\(self.pending\)/,'Remember which results belonged to earlier lookups'],
    [/^scope$/,'Is this a dedicated lookup?'],
    [/^document$/,'Is the agent reading a document?'],
    [/^pages = self\.pending\.keys\(\) - prior$/, 'Find unread results from this lookup','Ignore results that were already waiting before this lookup started.'],
    [/^pages$/, 'Are there more pages to read?'],
    [/^available\['next_page'\] =/, 'Offer the next page tool'],
    [/^available\['next_page'\].+enum/, 'Restrict the tool to this lookup’s results'],
    [/^not delegated and /,'Does the speaker have actions to check?'],
    [/^head \+=/, 'Add evidence of completed actions'],
    [/^messages = /,'Combine the system prompt and user request'],
    [/^not reply\.get\('tool_calls'\)/,'Did the model finish without requesting a tool?'],
    [/^fn\['name'\] != 'next_page'/,'Is the model repeating the same tool request?'],
    [/^scope and fn/,'Does the requested page belong to a different lookup?'],
    [/^step\.append/, 'Add the tool result to this round'],
    [/^steps\.append/,'Carry this round into the next model request']
  ],
  'Agent.focus':[
    [/^fn\.group not in \('core', 'paging'\)$/, 'Does this tool need a group?'],
    [/^not speaker and path\.stem\.startswith\('style-'\)/, 'Skip style notes for this worker?'],
    [/^section\.startswith\('My identity/, 'Is this the identity section?'],
    [/^'read' in words and re\.search/, 'Did the request mention reading a file?'],
    [/^self\.skills\.owner and \(not routed\)/, 'Can the owner choose a skill?'],
    [/^self\.skills\.active and \(not self\.skills\.lesson\)/, 'Is a skill active outside a lesson?'],
    [/^key in self\.skills\.active or parent in self\.skills\.active/, 'Is this skill or its parent active?'],
    [/^speaker$/, 'Is this the speaker?'],
    [/^t in notes$/, 'Is this a saved note?'],
    [/^session and \(t in session\.question or t in session\.answer\)/, 'Is this passage in the current exchange?'],
    [/^groups = /,'Group tools by capability'],
    [/^notes\.update/,'Collect reference material'],
    [/^past\.setdefault/,'Collect earlier requests'],
    [/^docs = /,'Combine tools, notes and conversation history'],
    [/^scores = /,'Measure similarity to the request'],
    [/^selected = exact or named/,'Choose relevant tool groups'],
    [/^memories = /,'Combine previous requests and notes'],
    [/^lexical = lexical_memory/,'Look for matching words'],
    [/^t in style or scores/,'Is this memory relevant?','Keep style guidance, strong similarity matches and passages found by word search.'],
    [/^rank = scores\[t\] \+ lexical/,'Combine meaning and word matches','Add the word-match score to the similarity score.'],
    [/^rank \+= random/,'Give saved notes a small randomized boost'],
    [/^candidates\.append/,'Add a passage to the shortlist'],
    [/^cost = pool_cost/,'Measure how much space the passage needs'],
    [/^fits = /,'Check the remaining space','Compare this passage with the remaining retrieval budget and its allowance.'],
    [/^competition\.append/,'Record the selection result'],
    [/^fits$/,'Does the passage fit?'],
    [/^entries\.append/,'Include the passage in context'],
    [/^remaining -=/,'Subtract the space used by this passage']
  ],
  'Agent.ask':[
    [/^system = /,'Prepare the system prompt'],
    [/^system \+=/,'Include additional instructions'],
    [/^retrieval\.extend/,'Add personal memories'],
    [/^retrieval\.insert/,'Prioritize supporting evidence'],
    [/^self\.last_turn =/,'Save this exchange']
  ],
  'Agent.generate':[
    [/^args = /,'Prepare the model request'],[/^tools$/,'Are any tools available?'],[/^args\['tools'\]/,'Offer tools to the model'],
    [/^budget = fit/,'Fit the request into the context window'],[/^not r\.ok/,'Did the model request fail?']
  ],
  'generate':[
    [/^body = json\.dumps/,'Package the messages for the local model'],
    [/^request = Request/,'Prepare the local model connection'],
    [/^result = json\.load/,'Read the model’s reply'],
    [/^not result\.get\('done'\)/,'Was the reply interrupted?']
  ],
  'build_context':[[/^instructions = /,'Combine system instructions and guidance']],
  'deliver':[[/^not answer\.strip/,'Is the reply empty?']],
  'fit':[
    [/^ordinary = /,'Filter earlier passages'],[/^entries = /,'Remove material already covered'],
    [/^messages\.extend/,'Include previous tool exchanges'],[/^messages\[0\] = /,'Add selected material to the system prompt'],
    [/^used = /,'Measure the complete prompt'],[/^used \+ reserve <= limit/,'Is there enough room for a reply?'],
    [/^entries\.pop/,'Drop a lower-ranked passage']
  ]
}

export function meaning(n,op){
  if(op.title)return [op.title,op.description]
  const match=rules[n.name]?.find?.(([pattern])=>pattern.test(op.expr))
  return match?.slice(1)
}

export function outcome(e){
  if(e.route)return e.route==='true'?'Yes':e.route==='false'?'No':'Route unclear'
  const changed='value' in e?[e.value]:Object.values(e.after||{})
  if(changed.length!==1)return ''
  const v=changed[0]
  if(typeof v==='number')return String(v)
  if(typeof v==='boolean')return v?'Yes':'No'
  if(v&&['list','set','dict','tuple','frozenset'].includes(v.type))return v.length+' '+(v.length===1?'item':'items')
  return ''
}
