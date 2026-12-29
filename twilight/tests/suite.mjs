import {homeCases as home} from './home.cases.mjs'
import {cameraCases as camera} from './camera.cases.mjs'
import {keyboardCases as keyboard} from './keyboard.cases.mjs'
import {museCases as muse} from './muse.cases.mjs'
import {musicCases as music} from './music.cases.mjs'
import {xfyunCases as xfyun} from './xfyun.cases.mjs'
const tests = {home,camera,keyboard,muse,music,xfyun}
const root = document.getElementById('scene')
const log=[]
let count=0
async function result(data){
  if(window.__TAURI__)
    await window.__TAURI__.core.invoke('rpc',{op:'shell.present',args:data})
  else log.push(data)
}
for (const name of Object.keys(tests)) {
  try {
    root.dataset.page=name==='xfyun'?'muse':name
    let screens=0
    await tests[name](root,()=>screens++)
    count++
    await result({page:'pass',name,screens})
  } catch(error){
    await result({page:'fail',name,reason:String(error).slice(0,112)})
  }
  root.replaceChildren()
}
await result({page:'done',count})
if (!window.__TAURI__) document.body.textContent = JSON.stringify(log)
