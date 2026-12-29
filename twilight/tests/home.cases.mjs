// Run in a WebView with the production stylesheet and a 1280 × 800 root.
import { mount } from '../web/home/index.js'

function check(ok, reason) {
  if (!ok) throw new Error(reason)
}

export async function homeCases(root, inspect = () => {}) {
  const requests = [], routes = [], errors = []
  let push, overlay, unsubscribed = false
  const host = {
    go: (route, params) => routes.push([route, params]),
    toast: text => errors.push(text),
    on(event, callback) {
      if (event==='muse.overlay') {
        overlay=callback
        return ()=>{overlay=null}
      }
      check(event === 'home.status', 'unexpected event')
      push = callback
      return () => { unsubscribed = true }
    },
    call(op, args = {}) {
      return new Promise((resolve, reject) => requests.push({ op, args, resolve, reject }))
    },
  }
  const take = op => {
    const next = requests.shift()
    check(next?.op === op, 'expected ' + op + ', got ' + next?.op)
    return next
  }
  const get = selector => root.querySelector(selector)
  const button = key => get(`[data-action="${key}"]`)
  const tap = key => button(key).click()
  const settle = async () => { await Promise.resolve(); await Promise.resolve() }
  const screen = async name => {
    for (const el of root.querySelectorAll('button, input')) {
      const rect = el.getBoundingClientRect()
      if (!rect.width || el.closest('[inert]')) continue
      check(rect.width >= 64 && rect.height >= 64 && rect.left >= 0 &&
        rect.top >= 0 && rect.right <= 1280 && rect.bottom <= 800, 'touch bounds ' + el.dataset.action)
      const top = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2)
      check(el.contains(top), 'touch overlap ' + el.dataset.action)
    }
    await inspect(name)
  }
  const now = Date.UTC(2026, 11, 26, 10, 36)
  const base = { now, night: false, twelve: false, paired: true, camera: true,
    direct: false, wifi: true, volume: 65, music: null }
  const dispose = mount(root, host)
  check(button('dial') && button('night').disabled, 'synchronous initial UI')
  take('home.status').reject(new Error('状态暂不可用'))
  await settle()
  check(!button('retry').hidden && errors.pop() === '状态暂不可用', 'retry available')
  tap('retry')
  push(base)
  take('home.status').resolve({ ...base, paired: false })
  await settle()
  check(button('retry').hidden && button('ask').textContent.includes('问 Muse'), 'push beats stale initial read')
  check(!get('.h-player').getBoundingClientRect().width, 'inactive player hidden')
  await screen('home')
  tap('timer')
  tap('five')
  tap('timerStart')
  const timer=take('home.prefs')
  check(timer.args.timer===600,'ten minute timer')
  timer.resolve({...base,timer:Math.floor(now/1000)+600})
  await settle()
  check(button('timerStart').textContent==='暂停','timer running')
  tap('timerClose')
  push(base)
  for (const key of ['muse', 'camera', 'music', 'wifi', 'ask']) tap(key)
  check(routes.map(([name]) => name).join() === 'muse,camera,music,wifi,muse', 'routes')
  check(routes[0][1].history && !routes.at(-1)[1]?.compose, 'history and voice shortcuts')

  tap('settings')
  await screen('settings')
  get('[data-style="muse"]').click()
  const choice=take('home.prefs')
  check(choice.args.desktop==='muse','style selection')
  choice.resolve({...base,desktop:'muse'})
  await settle()
  tap('back')
  const mountPhoto=take('home.portrait')
  check(mountPhoto.args.show,'attach only when visible')
  overlay({ticket:mountPhoto.args.ticket,available:false})
  mountPhoto.resolve(true)
  await settle()
  check(!button('portrait').classList.contains('is-ready'),'late attach cannot hide fallback')
  const photo=button('portrait').getBoundingClientRect()
  check(photo.left===496 && photo.top===156 && photo.width===288,'portrait overlay')
  const stable=button('ask').getBoundingClientRect().left
  await screen('Muse desktop')
  push({...base,desktop:'muse',twelve:true,night:true,music:{status:'Playing',title:'长标题'.repeat(30),artist:'测试',position:12,length:90,canPause:true}})
  check(button('ask').getBoundingClientRect().left===stable,'stable voice target')
  await screen('Muse desktop with playback')
  check(get('.h-player').getBoundingClientRect().top>=photo.bottom,'media below portrait')
  push({...base,desktop:'muse'})
  tap('portrait')
  check(routes.at(-1)[1].phone,'portrait opens a call confirmation')
  tap('ask')
  const popup=get('.h-standby')
  check(!popup.parentElement.inert && get('header').inert && routes.at(-1)[1].phone,'confirmation stays on the desktop')
  check(popup.getBoundingClientRect().top>photo.bottom && popup.scrollHeight<=popup.clientHeight,'dialog stays below portrait')
  await screen('standby')
  tap('stayHome')
  check(popup.parentElement.inert && !get('header').inert && routes.at(-1)[1].phone,'cancel preserves desktop')
  tap('ask')
  tap('listenAgain')
  const consent=routes.at(-1)[1]
  check(consent.standby && consent.takeChoice()==='continuous' && !consent.takeChoice(),'single use standby confirmation')
  tap('settings')
  check(!take('home.portrait').args.show,'release while hidden')
  get('[data-style="twilight"]').click()
  take('home.prefs').resolve(base)
  await settle()
  tap('twelve')
  const pref = take('home.prefs')
  check(pref.args.twelve && pref.args.night === false, 'complete preferences')
  pref.resolve({ ...base, twelve: true })
  await settle()
  check(button('dial').getAttribute('aria-label').includes('下午 06:36'), 'live 12-hour preview')
  tap('pure')
  await screen('pure')
  tap('dial')
  tap('night')
  take('home.prefs').reject(new Error('保存失败'))
  await settle()
  check(button('night').getAttribute('aria-pressed') === 'false' && errors.pop() === '保存失败', 'preferences rollback')

  push({ ...base, night: true, paired: false, wifi: false, volume: 0, camera: false })
  await screen('night')
  tap('ask')
  check(!routes.at(-1)[1]?.compose, 'unpaired goes to Muse')
  tap('volume')
  const slider = get('input')
  check(button('down').disabled && !button('up').disabled, 'zero volume')
  push({ ...base, volume: null })
  check(slider.disabled && button('down').disabled && button('up').disabled, 'missing volume')
  push(base)
  slider.value = 39
  slider.dispatchEvent(new Event('input'))
  push({ ...base, volume: 66 })
  check(slider.value === '39' && requests.length === 0, 'drag stays under the finger')
  slider.dispatchEvent(new Event('change'))
  const first = take('home.volume')
  check(first.args.value === 39, 'drag commits once')
  tap('up')
  tap('up')
  first.resolve({ ...base, volume: 39 })
  await settle()
  const last = take('home.volume')
  check(last.args.value === 49, 'coalesced steps')
  push({ ...base, now: now + 50, volume: 51 })
  last.resolve({ ...base, volume: 49 })
  await settle()
  check(slider.value === '51', 'late write cannot undo newer key event')
  tap('down')
  take('home.volume').reject(new Error('音量未能保存'))
  await settle()
  take('home.status').resolve({ ...base, volume: 46 })
  await settle()
  check(slider.value === '46' && errors.pop() === '音量未能保存', 'live level after a failed save')
  tap('back')

  const music = { status: 'Playing', title: '<img src=x> 合成长标题'.repeat(8), artist: '合成测试'.repeat(20),
    position: 122, length: 245, canPrevious: false, canNext: true, canPlay: false, canPause: true }
  push({ ...base, music })
  check(!get('img') && get('.h-track').textContent === music.title, 'metadata rendered as text')
  await screen('playing')
  tap('previous')
  tap('toggle')
  tap('next')
  const command = take('music.control')
  check(command.args.action === 'toggle' && !requests.length, 'disabled controls and duplicate prevention')
  command.resolve()
  await settle()
  take('home.status').resolve({ ...base, music: { ...music, status: 'Paused', canPlay: true, length: null } })
  await settle()
  check(get('.h-meter').hidden && button('toggle').getAttribute('aria-label') === '播放', 'refreshed capabilities')
  tap('openMusic')
  check(routes.at(-1)[0] === 'music', 'track opens player')
  tap('next')
  const pending = take('music.control')
  dispose()
  pending.resolve()
  push(base)
  tap('muse')
  await settle()
  check(unsubscribed && !requests.length && !errors.length && routes.at(-1)[0] === 'music', 'clean teardown')
  root.replaceChildren()
}
