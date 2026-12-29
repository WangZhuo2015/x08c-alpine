// Appended only to the ephemeral regression build. Use the real shell and IPC
// before running the isolated component cases in this same WebView.
async function verifyDesktop() {
  const waitFor = async selector => {
    for(let i=0;i<250;i++) {
      if (scene.querySelector(selector)) return
      await new Promise(resolve=>setTimeout(resolve,20))
    }
    throw new Error('missing '+selector+' on '+current)
  }
  await waitFor('.tw-home [data-action=night]:enabled')
  if (innerWidth!==1280 || innerHeight!==800) throw new Error('viewport '+innerWidth+'x'+innerHeight)
  const old=await call('home.status')
  await call('home.prefs',{night:!old.night,twelve:old.twelve})
  for (const [name,selector] of Object.entries({muse:'.mu-setup h1',camera:'.cam-primary',music:'.tw-music',wifi:'.kb-wifi'})) {
    const link=scene.querySelector('[data-action='+name+']')
    if (!supports(name)) {
      if (!link.hidden || link.offsetWidth || (name==='muse' && scene.querySelector('[data-action=ask]').offsetWidth)) throw new Error('unexpected launcher '+name)
      continue
    }
    if (!link.offsetWidth) throw new Error('missing launcher '+name)
    link.click()
    await waitFor(selector)
    document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))
    await waitFor('.tw-home [data-action=night]:enabled')
  }
  if ((await call('home.status')).night===old.night) throw new Error('preferences lost')
  await call('shell.present',{page:'pass',name:'ipc',visibility:document.visibilityState})
  dispose()
  scene.replaceChildren()
  // WKWebView suspends animation frames while the Mac is locked. Only the
  // component tests below use a virtual foreground and a software frame clock.
  // The real shell above and the interactive build retain OS visibility.
  if (document.hidden) {
    Object.defineProperty(document,'hidden',{configurable:true,value:false})
    window.requestAnimationFrame=fn=>setTimeout(()=>fn(performance.now()),16)
    window.cancelAnimationFrame=clearTimeout
  }
  await import('./checks/suite.js')
}
verifyDesktop().catch(error=>call('shell.present',{page:'error',reason:String(error).slice(0,130)}))
