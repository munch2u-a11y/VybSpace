// Both editors use this panel. It stores settings only, never the test inputs.
const kinds={native:'Use the settings above',bm25:'Rank documents · BM25',tfidf:'Rank documents · TF-IDF',
  formula:'Calculate a formula',template:'Compose text from fields',model:'Ask a local model',
  replace:'Replace text',trim:'Trim spaces',lower:'Lowercase',upper:'Uppercase',count:'Count words',filter:'Filter by score'}
export const ranking=name=>name==='BM25'?'bm25':name==='TF-IDF'?'tfidf':'native'
export function behaviorEditor(panel,api){
  const controls=new Map()
  let current,context
  function field(name,label,value,tag='input',numeric=false){
    const row=document.createElement('label'),editor=document.createElement(tag)
    editor.dataset.setting=name
    if(numeric){editor.type='number';editor.step='any'}
    if(tag==='textarea')editor.rows=3
    if(tag!=='select')editor.value=value??''
    row.append(label,editor)
    panel.append(row)
    controls.set(name,editor)
    return editor
  }
  function hint(text){
    const p=document.createElement('p')
    p.textContent=text
    panel.append(p)
  }
  function show(config={},options={}){
    context=options
    panel.replaceChildren()
    controls.clear()
    const {source='request',output=source,decision,wire}=options
    const kind=config.kind||'native'
    current=kind
    const select=field('kind','Behavior',null,'select')
    for(const [id,name] of Object.entries(kinds)){
      if(decision&&!['native','formula'].includes(id))continue
      select.add(new Option(id!=='native'?name:wire?'Pass fields unchanged':options.described?'Describe for builder · no test action':name,id))
    }
    select.value=kind
    select.onchange=()=>{
      const next={kind:select.value}
      if(['bm25','tfidf'].includes(kind)&&['bm25','tfidf'].includes(select.value)){
        for(const [key,editor] of controls)if(key!=='kind')next[key]=editor.value
      }
      show(next,options)
    }
    if(kind==='native'){
      if(wire)hint('Timing, conditions and selected fields still apply. A method name alone does not run a calculation.')
      else if(options.described)hint('Choose an action here to test the behavior. Instructions alone are a design for the builder.')
      return
    }
    const rank=['bm25','tfidf'].includes(kind)
    if(!['formula','template'].includes(kind))field('source',rank?'Query field':'Read field',config.source??source)
    if(!decision)field('output','Write result to',config.output??(rank&&!options.reply?'results':output)).readOnly=!!options.reply
    if(rank){
      const source=field('documentField','Documents field · optional',config.documentField)
      source.placeholder='Leave blank to use the documents below'
      field('documents','Reference documents · one per line',config.documents,'textarea').placeholder='2 | Design notes on memory\nTool selection guide'
      source.oninput=()=>{controls.get('documents').parentElement.hidden=!!source.value.trim()}
      source.oninput()
      hint('A weight before | multiplies the score. The default is 1. Inline documents are saved with the component. A documents field uses run inputs instead.')
      if(kind==='bm25'){
        field('k1','Word repetition · k1',config.k1??1.2,'input',true).min=0
        const b=field('b','Length adjustment · b',config.b??0.75,'input',true)
        b.min=0;b.max=1
        hint('Higher k1 rewards repeated words more. Set b from 0 to 1 to adjust for document length.')
      }
      field('boost','Score multiplier',config.boost??1,'input',true)
      field('minimum','Keep scores at or above',config.minimum??0,'input',true)
      field('expression','Final score formula',config.expression??'score * weight * boost')
      hint('Use score, weight, boost, length, avgdl and matches. Only documents matching a query word can pass.')
    }else if(kind==='formula'){
      field('expression',decision?'Yes when':'Formula',config.expression).placeholder=decision?'score >= 0.5':'score * 0.8 + recency * 0.2'
      hint('Use numeric input names with + − * / **, min, max, abs, sqrt, log or a comparison. Use underscores in field names instead of spaces.')
    }else if(kind==='filter'){
      field('minimum','Minimum score',config.minimum??0.5,'input',true)
    }else if(kind==='model'){
      const model=field('model','Local Ollama model',null,'select')
      model.add(new Option(config.model||'Choose a local model',config.model||''))
      api('models',{}).then(({models})=>{
        for(const name of models)if(name!==config.model&&!/embed|:cloud$/i.test(name))model.add(new Option(name,name))
      }).catch(e=>model.add(new Option(e.message,'')))
      field('text','System prompt',config.text??options.purpose,'textarea')
      hint('Run test sends the sample to this model. No tools are granted. Results vary by model.')
    }else if(kind==='template'){
      field('text','Text with {field} placeholders',config.text??'{'+source+'}','textarea')
    }else if(kind==='replace'){
      field('find','Find',config.find)
      field('text','Replace with',config.text)
    }
    if(!wire)hint(decision?'The comparison chooses the Yes or No branch.':'This action runs for this box. Other declared fields pass through.')
  }
  function read(){
    if(current==='native'||panel.hidden)return null
    const config={}
    for(const [name,field] of controls){
      const v=field.type==='number'?field.valueAsNumber:field.value
      if(field.type==='number'&&(!Number.isFinite(v)||!field.validity.valid))throw Error('Check '+field.parentElement.textContent+'.')
      if(['source','output','expression','model','find'].includes(name)&&!String(v).trim())throw Error('Complete the behavior settings.')
      if(['source','output','documentField'].includes(name)&&v.includes(','))throw Error('Use a single field name.')
      config[name]=['source','output','documentField'].includes(name)?v.trim():v
    }
    config.source??=context.source||'request'
    if(config.documentField)delete config.documents
    return config
  }
  return {show,read}
}

export function behaviorText(b){
  if(!b)return ''
  return ' · Run '+kinds[b.kind]+' with '+JSON.stringify(b)+(b.output?' → '+b.output:' → Yes/No')
}
