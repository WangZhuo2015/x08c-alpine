const root = document.getElementById('scene')
const log=[]
let count=0
async function result(data){
  if(window.__TAURI__)
    await window.__TAURI__.core.invoke('rpc',{op:'shell.present',args:data})
  else log.push(data)
}
const available = window.__TWILIGHT_CASES__ ?? ['home','camera','keyboard','muse','music','xfyun']
for (const name of available) {
  try {
    const module=await import('./'+name+'.cases.mjs')
    root.dataset.page=name==='xfyun'?'muse':name
    let screens=0
    await module[name+'Cases'](root,()=>screens++)
    count++
    await result({page:'pass',name,screens})
  } catch(error){
    await result({page:'fail',name,reason:String(error).slice(0,112)})
  }
  root.replaceChildren()
}
await result({page:'done',count})
if (!window.__TAURI__) document.body.textContent = JSON.stringify(log)
