// A shelf entry owns a copy of its descendants, links and referenced schemas.
// Parent links, workspace source paths and test inputs never enter the library.
const fields=s=>(s||'').split(',').map(f=>f.trim()).filter(Boolean)
export function snapshot(version,key){
  const entries=Object.entries(version.parts)
  const included=new Set()
  const owners=new Set([key])
  for(const parent of owners)for(const [id,p] of entries){
    if((p.scope||null)!==parent)continue
    if(!p.custom||!p.op)throw Error('This board contains workspace references. Save a self-contained visual system or step.')
    included.add(id)
    if(p.op==='system')owners.add(id)
  }
  const children=entries.filter(([id])=>included.has(id))
  const direct=children.map(([,p])=>p).filter(p=>(p.scope||null)===key)
  const input=direct.find(p=>p.op==='input')
  const returns=direct.filter(p=>['return','output'].includes(p.op))
  const part=key?{...version.parts[key]}:{
    op:'system',role:'engine',custom:true,name:version.name,note:version.note||'',purpose:version.purpose||version.name,
    gives:[...new Set(returns.flatMap(p=>fields(p.gives)))].join(', ')
  }
  if(part.op==='system'){
    if(!input)throw Error('Start the system with an input.')
    if(!direct.some(p=>p.op!=='input'))throw Error('Add a step inside this system first.')
    part.takes=input.gives
    if(!part.gives)part.gives=direct.find(p=>p.op==='system')?.gives
    if(!part.gives)throw Error('Add Return fields to define the system output.')
    if(part.outputMap)part.gives=part.outputMap.map(m=>m.from).join(', ')
    delete part.inputMap
    delete part.outputMap
  }
  delete part.x;delete part.y;delete part.moved;delete part.scope
  const tables=new Set([part.table,...children.map(([,p])=>p.table)])
  return structuredClone({part,
    parts:Object.fromEntries(children.map(([id,p])=>[id,{...p,scope:p.scope===key?null:p.scope}])),
    links:version.links.filter(e=>included.has(e.a)&&included.has(e.b)),
    tables:(version.tables||[]).filter(t=>tables.has(t.id))})
}

export function mount(version,item,id){
  const {parts,links,tables,part}=structuredClone(item)
  const ids=new Map(Object.keys(parts).map(k=>[k,'new:'+crypto.randomUUID()]))
  const schemas=new Map()
  for(const t of tables){
    const old=t.id,base=t.name
    t.id=crypto.randomUUID()
    schemas.set(old,t.id)
    let num=2
    while(version.tables?.some(v=>v.name.toLowerCase()===t.name.toLowerCase()))t.name=base+' '+num++
    ;(version.tables??=[]).push(t)
  }
  if(part.table)version.parts[id].table=schemas.get(part.table)
  for(const [k,p] of Object.entries(parts)){
    p.scope=p.scope?ids.get(p.scope):id
    if(p.table)p.table=schemas.get(p.table)
    version.parts[ids.get(k)]=p
  }
  for(const e of links)version.links.push({...e,a:ids.get(e.a),b:ids.get(e.b)})
}

function decide(r,data){
  const a=data[r.left],b=Object.hasOwn(data,r.right)?data[r.right]:r.right
  if(a===undefined)throw Error('Missing field '+r.left)
  const empty=a===null||a===''||Array.isArray(a)&&!a.length
  switch(r.op){
    case 'Is empty':return empty
    case 'Is not empty':return !empty
    case 'Equals':case 'Does not equal':{
      if(typeof a==='object'||typeof b==='object')throw Error('Choose a text or number field to compare.')
      return (String(a)===String(b))===(r.op==='Equals')
    }
    case 'Includes':
      if(typeof a==='string'||Array.isArray(a))return a.includes(b)
      throw Error('Includes needs text or a list.')
    case 'Greater than':case 'At least':case 'Less than':
      if(![a,b].every(n=>['string','number'].includes(typeof n)&&String(n).trim()&&Number.isFinite(Number(n))))throw Error('Compare two numbers.')
      return r.op==='Greater than'?+a>+b:r.op==='At least'?+a>=+b:+a<+b
    default:throw Error('This rule requires an implementation in the agent.')
  }
}

// Only run declared operations. A description by itself never counts as execution.
export async function testSystem(item,input,report,api,answer=''){
  const {parts,links}=item,stores=new Map()
  const pick=(data,keys)=>Object.fromEntries(keys.map(k=>{
    if(!Object.hasOwn(data,k))throw Error('Missing field '+k)
    return [k,data[k]]
  }))
  const apply=(config,input)=>api('behavior',{config,input})
  const empty=x=>x==null||x===''||Array.isArray(x)&&!x.length
  async function wire(e,data,branch){
    if(e.branch&&e.branch!==branch)return null
    if(e.timing==='fallback'&&!Object.values(data).every(empty))return null
    if(e.condition){
      const check=await apply({kind:'formula',expression:e.condition,source:''},data)
      if(typeof check.value!=='boolean')throw Error('Use a numeric comparison for the wire condition.')
      if(!check.value)return null
    }
    const incoming=e.fields?.length?pick(data,e.fields):data
    if(!e.behavior){
      if(!Object.hasOwn(e,'behavior')&&['BM25','TF-IDF'].includes(e.method)){
        throw Error(e.method+' is a label in this older draft. Open the wire and configure its ranking behavior.')
      }
      return incoming
    }
    const {value,evidence}=await apply(e.behavior,incoming)
    const sent={...incoming,[e.behavior.output]:value}
    report(null,{name:e.method},'',sent,evidence)
    return sent
  }
  async function step(id,p,data){
    let branch='',evidence
    if(p.behavior){
      const result=await apply(p.behavior,data)
      evidence=result.evidence
      if(p.op==='decision'){
        if(typeof result.value!=='boolean')throw Error('Use a comparison that returns Yes or No.')
        branch=result.value?'yes':'no'
      }else data={...data,[p.behavior.output]:result.value}
    }else if(p.op==='decision'){
      if(p.rule.op==='Overlaps'){
        const r=p.rule,rows=stores.get(p.table)||[]
        branch=rows.some(row=>row[r.startField]<data[r.end]&&row[r.endField]>data[r.left])?'yes':'no'
      }else branch=decide(p.rule,data)?'yes':'no'
    }else if(p.op==='system'){
      const mapped=p.inputMap?Object.fromEntries(p.inputMap.map(m=>[m.to,data[m.from]])):data
      data=await run(id,mapped)
      if(p.outputMap){
        const result=pick(data,p.outputMap.map(m=>m.from))
        data=Object.fromEntries(p.outputMap.map(m=>[m.to,result[m.from]]))
      }
    }else if(p.op==='filter'){
      const items=data[p.field]
      if(!Array.isArray(items)||!items.every(x=>Number.isFinite(x?.score)))throw Error('Use a list of results with numeric scores.')
      data={...data,[p.field]:items.filter(x=>x.score>=p.minimum)}
    }else if(['before','after'].includes(p.op)&&['trim','lower'].includes(p.action)){
      const text=data[p.field]
      if(typeof text!=='string')throw Error('Provide text for '+p.field+'.')
      data={...data,[p.field]:p.action==='trim'?text.trim():text.toLowerCase()}
    }else if(['write','read'].includes(p.op)){
      const rows=stores.get(p.table)||[]
      if(p.op==='write'){
        const record=Object.fromEntries(p.bindings.map(m=>[m.to,pick(data,[m.from])[m.from]]))
        rows.push(record)
        stores.set(p.table,rows)
        evidence={written:record}
      }else evidence={read:rows.slice()}
      const result=fields(p.gives)[0]
      data={...data,[result]:p.op==='write'?rows.at(-1):rows.slice()}
    }else if(!['input','return'].includes(p.op)){
      throw Error('Choose an executable behavior in the editor. A description alone requires the built agent.')
    }
    const out=pick(data,fields(p.gives))
    report(id,p,branch,out,evidence)
    return {out,branch}
  }
  async function visit(id,data,seen){
    const p=parts[id]
    if(seen.has(id))throw Error('Loop at '+p.name+'. Test loops in the built agent.')
    const path=new Set(seen).add(id)
    const {out,branch}=await step(id,p,data).catch(e=>{throw Error(p.name+' · '+e.message)})
    const next=links.filter(e=>e.a===id)
    if(['return','output'].includes(p.op)||p.op==='system'&&!next.length)return out
    const forward=async e=>{
      const sent=await wire(e,out,branch)
      if(sent===null)return null
      return {destination:parts[e.b].name,returned:await visit(e.b,sent,path)}
    }
    const parallel=next.filter(e=>e.timing==='parallel')
    const sequence=async()=>{
      const results=[]
      for(const e of next)if(e.timing!=='parallel')results.push(await forward(e))
      return results
    }
    const results=(await Promise.all([sequence(),...parallel.map(forward)])).flat().filter(Boolean)
    if(!results.length)throw Error(p.name+' · No outgoing path matched this result.')
    return results.length===1?results[0].returned:{branches:results}
  }
  async function run(scope,data){
    const starts=Object.keys(parts).filter(k=>(parts[k].scope||null)===scope&&parts[k].op==='input')
    if(starts.length!==1)throw Error('Use one input per system.')
    return visit(starts[0],data,new Set())
  }
  if(item.wire){
    const sent=await wire(item.wire,input,answer)
    return sent===null?{route:'Skipped'}:{route:'Passed',fields:sent}
  }
  if(item.part.op!=='system'){
    const {out,branch}=await step(null,item.part,input)
    return branch?{branch,fields:out}:out
  }
  return run(null,input)
}
