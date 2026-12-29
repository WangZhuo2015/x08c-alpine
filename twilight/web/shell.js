import { mount as home } from './home/index.js'

const { core, event } = window.__TAURI__
const call = (op, args = {}) => core.invoke('rpc', {op, args}).catch(error => {
  throw new Error(typeof error === 'string' ? error : '本机服务没有响应')
})
const scene = document.getElementById('scene')
const keyboard = document.getElementById('editor')
const notice = document.getElementById('toast')
const routes = Object.freeze({
  home: async () => ({ mount: home }),
  muse: () => import('./muse/index.js'),
  camera: () => import('./camera/index.js'),
  music: () => import('./music/index.js'),
  wifi: () => import('./keyboard/index.js')
})
let dispose, timeout, controller, version = 0, current = ''
const listeners = new Map()
function on(name, fn) {
  const group = listeners.get(name) || new Set()
  group.add(fn)
  listeners.set(name, group)
  return () => group.delete(fn)
}
function deliver({event: name, value}) {
  if (name === 'shell.cover' || name === 'shell.backlight') {
    const off = name === 'shell.cover' ? value.covered : !value.on
    document.documentElement.classList.toggle(name === 'shell.cover' ? 'covered' : 'dimmed',off)
  }
  if (name === 'home.elapsed') toast('计时结束')
  if (name === 'shell.open') {
    if (!controller && Object.hasOwn(routes, value.page)) go(value.page, value.params || {})
    return
  }
  for (const fn of listeners.get(name) || []) fn(value)
}
function toast(message) {
  clearTimeout(timeout)
  notice.textContent = String(message || '').slice(0,86)
  notice.hidden = !notice.textContent
  timeout = setTimeout(() => { notice.hidden = true; notice.textContent = '' }, 2700)
}
async function edit(options) {
  if (controller) return null
  const handle = controller = new AbortController()
  try {
    const module = await import('./keyboard/editor.js')
    if (handle.signal.aborted) return null
    scene.inert = true
    keyboard.hidden = false
    return await module.edit(keyboard, host, { ...options, signal: handle.signal })
  } finally {
    if (controller === handle) {
      scene.inert = false
      keyboard.hidden = true
      keyboard.replaceChildren()
      controller = null
      call('ime.close').catch(() => {})
    }
  }
}
async function go(page, params = {}) {
  if (!Object.hasOwn(routes, page) || !supports(page)) return
  const ticket = ++version
  try {
    const module = await routes[page]()
    if (ticket !== version) return
    controller?.abort()
    dispose?.()
    dispose = null
    // Keep the last painted surface until native handoff is complete.
    scene.inert = true
    toast('')
    await call('shell.page', {page})
    if (ticket !== version) return
    scene.replaceChildren()
    scene.dataset.page = current = page
    scene.inert = false
    dispose = module.mount(scene, host, params)
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (version === ticket) call('shell.present',{page}).catch(() => {})
    }))
  } catch {
    if (ticket !== version) return
    if (page !== 'home') {
      await go('home')
      toast('应用暂时无法打开')
    } else {
      toast('桌面连接中断，正在恢复')
      call('shell.present', {page:'error'}).catch(() => {})
    }
  }
}
let local = false
let apps = ['muse','music','camera']
const supports = name => name==='home' || name==='wifi' || apps.includes(name)
const host = Object.freeze({ supports, get local(){ return local }, call, go, on, toast, edit, abortEdit: () => controller?.abort() })
// The last single pixel is reserved by the evdev bridge for a lost input
// sequence. Pointer-capturing controls may still be the target of a click.
document.addEventListener('click', e => {
  if (e.detail && e.clientX === 1279 && e.clientY === 799) {
    e.stopImmediatePropagation()
    e.preventDefault()
  }
}, true)
document.addEventListener('contextmenu', e => e.preventDefault())
document.addEventListener('dragstart', e => e.preventDefault())
document.addEventListener('keydown', e => {
  if (e.isComposing || e.defaultPrevented) return
  if (e.key === 'Escape' && controller) controller.abort()
  else if (e.key === 'Escape' && current !== 'home') go('home')
})
async function launch() {
  await event.listen('x08-event', ({payload}) => deliver(payload))
  const start = await call('shell.ready')
  local = start?.local === true
  if (Array.isArray(start?.apps)) apps = apps.filter(name=>start.apps.includes(name))
  await go(supports(start?.page) ? start.page : 'home',start?.params || {})
  // Resolve local ES modules once the clock has appeared. No app is mounted
  // or entitled to make SDK calls until its own route is selected.
  requestAnimationFrame(() => requestAnimationFrame(() => {
    for (const name of [...apps,'wifi']) routes[name]().catch(() => {})
  }))
  setInterval(() => {
    if (current) call('shell.present',{page:current}).catch(() => {})
  },12000)
}
launch().catch(() => toast('本机服务连接中断'))
