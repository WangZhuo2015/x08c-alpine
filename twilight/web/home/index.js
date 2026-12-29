import { dial, digits, icon } from './art.js'
import { dialAt, progressAt } from './clock.js'

const desktops = {twilight:'暮光', muse:'Muse'}
let portraitTicket = Date.now()*1000
const knownLevel = n => Number.isFinite(n) && n >= 0 && n <= 100
const statusLabels = { Playing: '正在播放', Paused: '已暂停', Stopped: '已停止' }

function launcher(route, label) {
  return `<button data-action="${route}">
    <span class="h-symbol">${icon(route)}</span>
    <span><span class="h-app-name">${label}</span><span class="h-detail"></span></span>${icon('right')}
  </button>`
}

function preference(key, symbol, label) {
  return `<button data-action="${key}" role="switch" aria-label="${label}" aria-checked="false" disabled>
    ${icon(symbol)}<span>${label}</span><span class="h-switch"></span>
  </button>`
}

const speaker = icon('audio') + icon('muted')
const signal = icon('wifi') + icon('offline')
const markup = `
  <header>
    <div class="h-brand">${icon('dusk')}暮光</div>
    <div class="h-tools">
      <button data-action="wifi" aria-label="无线网络">${signal}<span>Wi-Fi</span></button>
      <button data-action="volume" aria-label="调节音量">${speaker}<span>—</span></button>
      <button data-action="night" aria-label="夜间配色" aria-pressed="false" disabled>${icon('moon')}${icon('sun')}</button>
      <button data-action="timer" aria-label="计时器">${icon('clock')}<span></span></button>
      <button data-action="settings"  aria-label="系统设置">${icon('gear')}</button>
    </div>
  </header>
  <div class="h-veil" inert>
  <section class="h-standby" role="dialog" aria-modal="true" aria-labelledby="h-standby-title">
    <strong id="h-standby-title">唤醒后通话</strong>
    <p>开麦后在本机识别「Hey Muse」。唤醒或点按形象后会接通并实时发送声音。连续待机会在正常挂断后重新开麦，随时可关闭。</p>
    <div><button data-action="stayHome">取消</button>
      <button data-action="listenOnce">仅一次</button>
      <button data-action="listenAgain">连续待机</button></div>
  </section></div>
  <dialog class="h-countdown" aria-label="计时器">
    <div><button data-action="timerClose">返回</button><b>计时器</b><button data-action="timerClear">清除</button></div>
    <output></output>
    <div class="h-minutes"><button data-action="less">− 1</button><button data-action="more">＋ 1</button>
      <button data-action="five">＋ 5</button><button data-action="ten">＋ 10</button></div>
    <button data-action="timerStart">开始</button>
  </dialog>
  <button data-action="profile" hidden>同步形象</button>
  <button data-action="portrait"  aria-label="打开 Muse" hidden>${icon('muse')}</button>
  <button data-action="dial">
    ${dial}
    <span class="h-date"><span></span><span></span><span></span></span>
  </button>
  <button data-action="ask">${icon('wave')}<span>打开 Muse</span></button>
  <section class="h-player" aria-label="Apple Music" hidden>
    <button data-action="openMusic">
      <span class="h-track" dir="auto"></span>
      <span class="h-byline"><span></span><bdi></bdi></span>
    </button>
    <div class="h-transport">
      <button data-action="previous" aria-label="上一首">${icon('previous')}</button>
      <button data-action="toggle" aria-label="播放">${icon('play')}${icon('pause')}</button>
      <button data-action="next" aria-label="下一首">${icon('next')}</button>
    </div>
    <div class="h-meter" hidden><span></span><div><div></div></div><span></span></div>
  </section>
  <nav aria-label="应用">
    ${launcher('muse', 'Muse')}
    ${launcher('camera', '摄像头')}
    ${launcher('music', 'Apple Music')}
  </nav>
  <button data-action="back" aria-label="返回桌面">${icon('back')}系统设置</button>
  <section class="h-desktops" aria-label="选择桌面">
    <h2>桌面样式</h2>
    <div>${Object.entries(desktops).map(([id,name])=>`<button data-action="desktop" data-style="${id}" disabled>${icon(id==='muse'?'muse':'dusk')}${name}</button>`).join('')}</div>
  </section>
  <button data-action="pure">${icon('expand')}纯时钟</button>
  <section class="h-options" aria-label="系统设置">
    <h2>连接与声音</h2>
    <div class="h-group">
      <button data-action="wifi">${signal}<span>无线网络</span><span class="h-detail">Wi-Fi</span>${icon('right')}</button>
      <div class="h-level">
        <div>${speaker}全局音量<output>—</output></div>
        <div>
          <button data-action="down" aria-label="减小音量" disabled>${icon('minus')}</button>
          <input type="range" min="0" max="100" step="1" aria-label="全局音量" disabled>
          <button data-action="up" aria-label="增大音量" disabled>${icon('plus')}</button>
        </div>
      </div>
    </div>
    <h2>显示</h2>
    <div class="h-group">
      ${preference('night', 'moon', '夜间配色')}
      ${preference('twelve', 'clock', '12 小时制')}
    </div>
  </section>
  <button data-action="retry" hidden>重新获取状态</button>`

const template = document.createElement('template')
template.innerHTML = markup

function put(node, text) {
  if (node.textContent !== text) node.textContent = text
}

export function mount(root, host, params = {}) {
  const home = document.createElement('div')
  home.className = 'tw-home'
  home.append(template.content.cloneNode(true))
  const get = selector => home.querySelector(selector)
  const button = action => get(`[data-action="${action}"]`)
  const supports = host.supports ?? (()=>true)
  const nav = get('nav')
  for (const link of nav.children) link.hidden = !supports(link.dataset.action)
  const count = nav.querySelectorAll('button:not([hidden])').length
  nav.hidden = !count
  if (count) nav.style.gridTemplateColumns = 'repeat('+count+', minmax(0,1fr))'
  button('ask').hidden = get('.h-desktops').hidden = !supports('muse')
  const clock = button('dial')
  const numerals = clock.querySelectorAll('path')
  const [date, weekday, period] = clock.querySelectorAll('.h-date span')
  const player = get('.h-player')
  const meter = get('.h-meter')
  const fill = get('.h-meter div div')
  const slider = get('input')
  const night = get('.h-options [data-action="night"]')
  const twelve = button('twelve')
  const retry = button('retry')
  const wifi = get('.h-options [data-action="wifi"]')
  const events = new AbortController()
  let state, wake, disposed = false, controlling = false
  let anchor = performance.now(), epoch = Date.now(), revision = 0
  let lastDial = '', preview = null
  let view = params.settings === true ? 'settings' : 'home'

  const veil=get('.h-veil')
  function confirmVoice(open) {
    // Retain the layout and compositor layer while the user visits the desktop.
    // Only the active surface can receive focus or a pointer event.
    if (open===!veil.inert) return
    for (const child of home.children) child.inert=child===veil ? !open : open
    button(open?'stayHome':'ask').focus({preventScroll:true})
  }
  const countdown=get('.h-countdown')
  let minutes=5, remaining=0, settingTimer=false
  async function changeTimer(timer) {
    if (settingTimer || !state) return
    settingTimer=true
    const before=revision
    try {
      const data=await host.call('home.prefs',{timer})
      if (!disposed) acceptReply(data,before)
    } catch(error) { report(error) }
    finally { settingTimer=false }
  }
  function updateTimer(now) {
    const timer=state?.timer || 0
    const paused=timer<0
    remaining=paused ? -timer : Math.max(0,timer-Math.floor(now/1000))
    const text=remaining ? Math.floor(remaining/60)+':'+String(remaining%60).padStart(2,'0') : timer?'时间到':''
    const label=button('timer')
    put(label.querySelector('span'),text)
    label.setAttribute('aria-label','计时器 '+(paused?'已暂停 ':'')+text)
    label.classList.toggle('active',!!timer)
    if (!countdown.open) return
    put(countdown.querySelector('output'),text || minutes+' 分钟')
    get('.h-minutes').hidden=!!remaining
    button('less').disabled=minutes<=1
    button('timerClear').disabled=!timer
    put(button('timerStart'),remaining?(paused?'继续':'暂停'):timer?'重新设置':'开始')
  }

  // Use the host's wall clock, advancing it without querying the service.
  // The dial wakes on minute boundaries. Only a visible playing track needs seconds.
  function tick() {
    clearTimeout(wake)
    if (disposed) return
    const delta = performance.now() - anchor
    const time = dialAt(epoch + delta, state?.twelve)
    const { face } = time
    for (let i = 0; i < 4; i++) {
      if (face[i] !== lastDial[i]) numerals[i].setAttribute('d', digits[face[i]])
    }
    lastDial = face
    put(date, time.date)
    put(weekday, time.weekday)
    put(period, time.period)
    const label = `${time.date} ${time.weekday} ${time.period} ${face.slice(0, 2)}:${face.slice(2)}，` +
      (view === 'pure' ? '返回桌面' : '进入纯时钟')
    if (clock.getAttribute('aria-label') !== label) clock.setAttribute('aria-label', label)

    updateTimer(epoch+delta)
    let delay = state?.timer>0 && remaining ? Math.min(time.delay,1000-(epoch+delta)%1000) : time.delay
    const progress = view === 'home' && progressAt(state?.music, delta)
    if (progress) {
      put(meter.firstElementChild, progress.position)
      put(meter.lastElementChild, progress.duration)
      fill.style.transform = `scaleX(${progress.fraction})`
      delay = Math.min(delay, progress.delay)
    }
    if (!document.hidden) wake = setTimeout(tick, Math.ceil(delay))
  }

  const portrait = button('portrait')
  let attached=false, ticket=0, failedTicket=0
  function desktop() {
    const style=supports('muse') && state?.desktop==='muse'?'muse':'twilight'
    if (!veil.inert && (view!=='home' || style!=='muse' || !state?.paired)) confirmVoice(false)
    if (home.dataset.desktop!==style) home.dataset.desktop=style
    const visible=style==='muse' && view==='home'
    portrait.hidden=!visible
    button('profile').hidden=!visible || !state?.paired || portrait.classList.contains('is-ready')
    const want=visible && !!state?.paired
    if (want===attached) return
    attached=want
    portrait.classList.remove('is-ready')
    const request=ticket=++portraitTicket
    host.call('home.portrait',{show:want,ticket}).then(ok=>{
      if (!disposed && request===ticket && request!==failedTicket && want && ok) {portrait.classList.add('is-ready');button('profile').hidden=true}
    }).catch(()=>{})
  }
  function show(next) {
    view = next
    home.dataset.view = view
    desktop()
    tick()
  }

  function renderPlayer(music) {
    player.hidden = !music
    if (!music) {
      put(get('.h-track'), '')
      put(get('.h-byline bdi'), '')
      return
    }
    const playing = music.status === 'Playing'
    const timed = !!progressAt(music, 0)
    meter.hidden = !timed
    player.classList.toggle('h-timed', timed)
    player.classList.toggle('h-playing', playing)
    put(get('.h-track'), music.title?.trim() || 'Apple Music')
    put(get('.h-byline span'), statusLabels[music.status] || '')
    put(get('.h-byline bdi'), music.artist?.trim() || '')
    button('previous').disabled = controlling || !music.canPrevious
    button('next').disabled = controlling || !music.canNext
    button('toggle').disabled = controlling || !(playing ? music.canPause : music.canPlay)
    button('toggle').setAttribute('aria-label', playing ? '暂停' : '播放')
  }

  function renderVolume(value) {
    const known = knownLevel(value)
    const label = known ? value + '%' : '暂不可用'
    home.classList.toggle('h-silent', value === 0)
    put(get('[data-action="volume"] span'), known ? label : '—')
    button('volume').setAttribute('aria-label', '调节音量，' + label)
    put(get('output'), label)
    button('down').disabled = !known || value <= 0
    button('up').disabled = !known || value >= 100
    slider.disabled = !known
    slider.setAttribute('aria-valuetext', label)
    if (slider.valueAsNumber !== (known ? value : 0)) slider.value = known ? value : 0
    slider.style.setProperty('--level', slider.value + '%')
  }

  // Coalesce rapid volume taps while a write is pending. A pushed state may
  // update the confirmed level without moving the thumb under a finger.
  let volumeTarget = null, writing = false, saving = false
  function renderPrefs() {
    desktop()
    for (const option of home.querySelectorAll('[data-style]')) {
      option.setAttribute('aria-pressed',String(option.dataset.style===home.dataset.desktop))
      option.disabled=saving
    }
    home.classList.toggle('h-night', !!state.night)
    button('night').setAttribute('aria-pressed', String(state.night))
    night.setAttribute('aria-checked', String(state.night))
    twelve.setAttribute('aria-checked', String(state.twelve))
    night.disabled = twelve.disabled = button('night').disabled = saving
  }

  function apply(data) {
    if (disposed) return
    revision++
    state = data
    anchor = performance.now()
    epoch = Number.isFinite(data.now) ? data.now : Date.now()
    retry.hidden = true
    const network = data.local ? 'Mac 离线' : data.wifi ? '已连接' : '未连接'
    home.classList.toggle('h-disconnected', !data.wifi)
    put(get('[data-action="wifi"] span'), network)
    button('wifi').setAttribute('aria-label', '无线网络，' + network)
    put(wifi.querySelector('.h-detail'), network)
    put(get('[data-action="ask"] span'), data.paired ? (data.desktop==='muse'?'开启语音待机':'问 Muse') : '配对 Muse')
    put(get('nav [data-action="muse"] .h-app-name'),data.desktop==='muse' && data.paired?'对话记录':'Muse')
    put(get('nav [data-action="muse"] .h-detail'), data.paired ? '对话记录' : '连接手机')
    put(get('nav [data-action="camera"] .h-detail'), data.camera || data.direct ? '查看画面' : '设置摄像头')
    put(get('nav [data-action="music"] .h-detail'), data.music ? '返回播放器' : '浏览曲库')
    renderPrefs()
    renderVolume(preview ?? volumeTarget ?? data.volume)
    if (data.local) {
      put(get('nav [data-action="muse"] .h-detail'),'离线阅读')
      put(get('nav [data-action="camera"] .h-detail'),'镜头目录')
      put(get('nav [data-action="music"] .h-detail'),'本地资料库')
      put(get('[data-action="ask"] span'),'打开 Muse')
    }
    renderPlayer(supports('music') ? data.music : null)
    tick()
  }

  function report(error) {
    if (!disposed) host.toast(error.message || '操作失败，请重试')
  }

  async function refresh() {
    const before = revision
    retry.disabled = true
    try {
      const result = await host.call('home.status')
      acceptReply(result, before)
    } catch (error) {
      if (!disposed && before === revision) {
        retry.hidden = false
        report(error)
      }
    } finally {
      retry.disabled = false
    }
  }

  // Updates can arrive through both IPC replies and events. Only compare
  // timestamps when snapshots race, so a later RTC correction can move back.
  function acceptReply(data, before) {
    if (before === revision || data.now > state.now) apply(data)
  }

  async function savePref(key,style) {
    if (!state || saving) return
    saving = true
    renderPrefs()
    try {
      const { night, twelve } = state
      const before = revision
      const data = await host.call('home.prefs', key==='desktop'?{desktop:style}:{ night, twelve, [key]: !state[key] })
      acceptReply(data, before)
    } catch (error) {
      report(error)
    } finally {
      saving = false
      if (!disposed) renderPrefs()
    }
  }

  async function setVolume(value) {
    volumeTarget = Math.min(100, Math.max(0, value))
    renderVolume(volumeTarget)
    if (writing) return
    writing = true
    try {
      while (!disposed && volumeTarget !== null) {
        const value = volumeTarget
        const before = revision
        const result = await host.call('home.volume', { value })
        if (value === volumeTarget) volumeTarget = null
        acceptReply(result, before)
      }
    } catch (error) {
      volumeTarget = null
      report(error)
      // A failed durable save may still have changed the live volume.
      if (!disposed) void refresh()
    } finally {
      writing = false
      if (!disposed) renderVolume(preview ?? state.volume)
    }
  }

  async function control(action) {
    if (controlling || !state?.music) return
    controlling = true
    renderPlayer(state.music)
    try {
      await host.call('music.control', { action })
      if (!disposed) await refresh()
    } catch (error) {
      report(error)
    } finally {
      controlling = false
      if (!disposed) renderPlayer(state.music)
    }
  }

  function click(event) {
    const target = event.target.closest('button')
    if (!target || target.disabled || target.closest("[inert]")) return
    const action = target.dataset.action
    switch (action) {
      case 'profile': return host.go('muse',{profile:true})
      case 'timer': countdown.showModal();tick();return
      case 'timerClose': return countdown.close()
      case 'timerClear': return changeTimer('clear')
      case 'timerStart': return changeTimer(remaining?(state.timer<0?'resume':'pause'):state?.timer?'clear':minutes*60)
      case 'less':case 'more':case 'five':case 'ten':
        minutes=Math.max(1,minutes+({less:-1,more:1,five:5,ten:10})[action])
        tick()
        return
      case 'settings': case 'volume': return show('settings')
      case 'back': return show('home')
      case 'dial': case 'pure': return show(view === 'pure' ? 'home' : 'pure')
      case 'wifi': return host.go('wifi', { returnTo: 'home', settings:view==='settings' })
      case 'desktop':
        if (home.dataset.desktop!==target.dataset.style) return savePref('desktop',target.dataset.style)
        return
      case 'portrait': return host.go('muse',{phone:!!state?.paired})
      case 'ask':
        if (host.local) return host.go('muse',{history:true})
        if (state?.desktop!=='muse' || !state?.paired) return host.go('muse',{})
        confirmVoice(true)
        return
      case 'stayHome': return confirmVoice(false)
      case 'listenOnce': case 'listenAgain': {
        if (veil.inert || !state?.paired || disposed || document.hidden ||
            document.documentElement.matches('.dimmed,.covered')) return
        confirmVoice(false)
        // The one-use choice cannot be serialized or supplied by shell.open.
        let choice=action==='listenAgain'?'continuous':'once'
        return host.go('muse',{standby:true, takeChoice:()=>{
          const result=choice
          choice=null
          return result
        }})
      }
      case 'muse': return host.go('muse',{history:true})
      case 'camera': case 'music': return host.go(action)
      case 'openMusic': return host.go('music')
      case 'previous': case 'next': case 'toggle': return control(action)
      case 'night': case 'twelve': return savePref(action)
      case 'down': case 'up': return setVolume(Number(slider.value) + (action === 'up' ? 5 : -5))
      case 'retry': return refresh()
    }
  }

  const options = { signal: events.signal }
  home.addEventListener('click', click, options)
  document.addEventListener('keydown', e => {
    if (e.key==='Escape' && !veil.inert) confirmVoice(false)
  }, options)
  slider.addEventListener('input', () => {
    preview = Number(slider.value)
    renderVolume(preview)
  }, options)
  slider.addEventListener('change', () => {
    preview = null
    setVolume(Number(slider.value))
  }, options)
  slider.addEventListener('pointercancel', () => {
    preview = null
    renderVolume(volumeTarget ?? state?.volume)
  }, options)
  document.addEventListener('visibilitychange', tick, options)
  show(view)
  root.replaceChildren(home)
  const unsubscribe = host.on('home.status', apply)
  const watchOverlay = host.on('muse.overlay', data=>{
    if (data.ticket===ticket && !data.available) {
      failedTicket=ticket
      button('profile').hidden=view!=='home' || state?.desktop!=='muse' || !state?.paired
      portrait.classList.remove('is-ready')
    }
  })
  refresh()
  return () => {
    disposed = true
    events.abort()
    unsubscribe()
    watchOverlay()
    clearTimeout(wake)
  }
}
