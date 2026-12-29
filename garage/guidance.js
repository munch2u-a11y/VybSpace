// These defaults explain the selected building blocks. Never infer extra actions from a name.
const operations={
 input:'Accept the caller’s fields once. Keep the original request available.',
 model:'Assemble the selected context, invoke the configured model and surface errors or incomplete replies.',
 decision:'Evaluate the specified rule once per visit. Follow its Yes or No route and any unconditional paths.',
 system:'Map the incoming fields to the child board. Run its real entry and map returned fields back to the caller.',
 before:'Transform the selected input before the target runs. Preserve unrelated fields.',
 after:'Transform the returned fields after the source finishes. Preserve unrelated fields.',
 filter:'Filter scored candidates at the inclusive threshold, keeping order and source information.',
 return:'Return only the named fields to the caller and stop this path.',
 read:'Read the specified records using the declared fields. Distinguish missing data from a failed read.',
 write:'Verify the requested record mutation after commit. Do not duplicate a write on retry.',
 formula:'Calculate the stated expression with the supplied variables and expose its result at the decision or consumer.',
 tool:'Pass only declared arguments to the allowed tool. Return its result or error to the caller.',
 skill:'Load the selected instructions when applicable. Keep choosing a skill separate from invoking a tool.',
 worker:'Give the named subagent only its mapped task and context. Return its result to its caller.',
 output:'Deliver the final response once and end this path.',
 custom:'Implement the stated job and field contract. Identify missing behavior instead of inventing it.'
}
const methods={
 'BM25':'Rank the specified candidates against the query using term frequency, document length and corpus statistics. Preserve candidate identity.',
 'TF-IDF':'Compare weighted query and candidate vectors using cosine similarity. Preserve candidate identity.',
 Embeddings:'Use the same embedding model and dimensions for query and candidates.',
 Rerank:'Rescore the supplied candidates without fetching new ones.',
 'Tool call':'Invoke the specified tool with the mapped arguments and propagate its actual result.',
 Delegate:'Transfer the scoped task and return its result to the parent.',
 'Cosine similarity':'Compare vector directions and handle zero-length inputs explicitly.',
 'Keyword match':'Match the specified terms against the selected fields.',
 'Hybrid search':'Combine the specified keyword and vector results using the requested fusion rule.',
 'Vector search':'Search the selected vector index and retain item IDs and similarity scores.',
 Retrieve:'Fetch matching items from the named source and retain their provenance.',
 Read:'Read the selected value without mutating it.',Write:'Store only the specified fields and check the result.',
 Filter:'Retain items meeting the stated predicate.',Summarize:'Condense only the supplied information.',
 Validate:'Check the stated constraints and route failures explicitly.',
 'Return result':'Hand the selected result back to the caller.',
 Continue:'Forward the chosen fields to the destination.',Parallel:'Use the specified timing for this connection.',
 Fallback:'Use this path when the source produces no result.'
}
export function explain(part){
  const kind=part.behavior?.kind
  if(kind==='bm25'||kind==='tfidf')return methods[kind==='bm25'?'BM25':'TF-IDF']
  const actions={
    template:'Replace each {field} with the supplied value. Preserve the surrounding text.',
    model:'Use this Ollama model and its exact system prompt. Do not grant tools implicitly.',
    replace:'Replace all exact matches in the input text, leaving other text unchanged.',
    trim:'Remove only leading and trailing whitespace.',
    lower:'Convert the input text to lowercase.',upper:'Convert the input text to uppercase.',
    count:'Count whitespace-separated words in the selected field.',
    formula:part.op==='decision'?'Evaluate this comparison once. True goes to Yes and false goes to No.':'Compute the specified numeric expression using the named incoming fields.',
    filter:'Keep scores at or above the minimum in their original order.'
  }
  if(Object.hasOwn(actions,kind))return actions[kind]
  if(kind)return 'Use the attached executable settings for this operation.'
  if(part.method&&Object.hasOwn(part,'behavior')&&!part.behavior)
    return 'The test passes fields unchanged. Intended method · '+(Object.hasOwn(methods,part.method)?methods[part.method]:'Use the stated field contract.')
  const option=part.method||part.op
  const hints=part.method?methods:operations
  return Object.hasOwn(hints,option)?hints[option]:'Use the stated purpose and field mappings.'
}
export function guidance(part){
  const note=part.note?.trim()
  return (note?'\n    Designer note for this '+(part.method?'wire':'box')+' only · '+JSON.stringify(note):'')+
    '\n    Default meaning · '+explain(part)
}

const line=value=>String(value).replace(/[|\r\n]/g,' ').trim()
export function wireTag(e){
  return '# vyb-wire: '+line(e.method)+' | '+line(e.note||e.behavior?.output||e.fields?.join(', ')||'Pass the selected fields.')
}
export function boxTag(p,role){
  return '# vyb: '+role+' | '+line(p.name)+' | '+line(p.purpose||p.note||p.name)
}
