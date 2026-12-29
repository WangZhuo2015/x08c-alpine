import { button, el, icon } from './ui.js'
export { edit } from './editor.js'

const pageSize = 5

// Always associate using the original identifier. Show bytes for names
// that could otherwise look identical or change the direction of the UI.
function displayName(ssid) {
  if (ssid.trim() !== ssid || /[\p{C}\uFFFD]/u.test(ssid)) {
    return 'HEX  ' + Array.from(new TextEncoder().encode(ssid),
      byte => byte.toString(16).padStart(2, '0')).join(' ')
  }
  return ssid
}

export function mount(root, host, params = {}) {
  const panel = el('section', 'kb-ui kb-wifi')
  const head = el('header', 'kb-header')
  const back = button('返回', () => {
    if (!closed && phase !== 'editing') host.go(params.returnTo || 'home',params.settings ? {settings:true} : {})
  }, 'kb-back', 'back')
  head.append(back, el('span', 'kb-title', 'Wi-Fi 设置'), el('span', 'kb-band', '2.4 GHz  ·  WPA2 个人版'))
  const status = el('div', 'kb-status')
  status.setAttribute('role', 'status')
  const scan = button('重新扫描', () => load(), 'kb-done', 'refresh')
  const card = el('div', 'kb-card')
  card.append(status, scan)
  const nearby = el('div', 'kb-nearby')
  panel.append(head, card, nearby)
  root.append(panel)

  let phase = 'idle', closed = false, page = 0
  let active = '', networks = [], hint = ''

  function row(item) {
    const current = item.ssid === active
    const enabled = !current && item.supported
    const node = button('', () => select(item), 'kb-network')
    node.disabled = !enabled || phase !== 'idle'
    if (current) node.classList.add('kb-current')
    const name = el('bdi', 'kb-ssid', displayName(item.ssid))
    if (name.textContent.startsWith('HEX  ')) name.classList.add('kb-hex')
    const signal = el('span', 'kb-strength', item.signal + '%')
    const action = el('span', 'kb-action', current ? '已连接' : !enabled ? (item.secure?'需 WPA2 个人版':'开放网络未启用') :
      item.secure ? '输入密码' : '开放网络')
    if (item.secure) action.prepend(icon('lock'))
    if (current || enabled) action.append(icon(current ? 'check' : 'right'))
    node.append(icon('wifi', item.signal), name, signal, action)
    return node
  }

  function list() {
    nearby.replaceChildren()
    const bar = el('div', 'kb-list-head')
    bar.append(el('span', '', '附近网络'), el('span', '', networks.length + ' 个'))
    nearby.append(bar)
    if (!networks.length) {
      const box = el('div', 'kb-notice')
      box.append(icon('search'), el('span', '', '没有找到附近网络'),
        el('span', 'kb-note', '请确认路由器已开启 2.4 GHz Wi-Fi，再重新扫描'))
      nearby.append(box)
      return
    }
    const entries = el('div', 'kb-entries')
    entries.append(...networks.slice(page * pageSize, (page + 1) * pageSize).map(row))
    nearby.append(entries)
    const pages = Math.ceil(networks.length / pageSize)
    if (pages > 1) {
      const foot = el('div', 'kb-pages')
      const flip = step => {
        if (closed || phase !== 'idle') return
        page = Math.min(pages - 1, Math.max(0, page + step))
        list()
      }
      const prev = button('上一页', () => flip(-1), '', 'left')
      const next = button('下一页', () => flip(1))
      next.append(icon('right'))
      prev.disabled = page === 0
      next.disabled = page === pages - 1
      foot.append(prev, el('span', '', (page + 1) + ' / ' + pages), next)
      nearby.append(foot)
    }
  }

  function showStatus(label, name, message, level) {
    status.classList.toggle('kb-offline', !name && phase === 'idle')
    const badge = el('div', 'kb-badge')
    badge.append(icon('wifi', level))
    status.replaceChildren(badge, el('span', 'kb-state', label))
    if (name) status.append(el('bdi', 'kb-active', displayName(name)))
    if (message) status.append(el('span', 'kb-note', message))
  }

  function display() {
    panel.dataset.phase = phase
    scan.disabled = phase !== 'idle'
    back.disabled = phase === 'editing'
    const current = networks.find(item => item.ssid === active)
    showStatus(active ? '已连接' : '未连接', active, hint ||
      (active ? '' : '选择附近的网络以连接'), current?.signal)
    list()
  }

  async function select(item) {
    if (closed || phase !== 'idle' || !item.supported || item.ssid === active) return
    if (!item.secure) {
      phase = 'confirm'
      scan.disabled = true
      const box = el('div', 'kb-notice')
      const actions = el('div', 'kb-actions')
      actions.append(button('取消', () => {
        phase = 'idle'
        display()
      }), button('连接', () => {
        if (phase === 'confirm') load(item.ssid, '')
      }, 'kb-done', 'check'))
      box.append(el('span', '', '连接开放网络？'), el('bdi', 'kb-active', displayName(item.ssid)),
        el('span', 'kb-note', '此网络无需密码，传输可能不受保护。'), actions)
      nearby.replaceChildren(box)
      return
    }

    phase = 'editing'
    back.disabled = scan.disabled = true
    try {
      // The password keyboard resolves only on its explicit “连接” button.
      const password = await host.edit({ mode: 'password', initial: '', title: 'Wi-Fi 密码 · ' + displayName(item.ssid) })
      if (closed) return
      if (password !== null) {
        if (typeof password === 'string' && /^[ -~]{8,63}$/.test(password)) {
          load(item.ssid, password)
          return
        }
        hint = '密码需为 8 至 63 位可打印英文字符'
      }
    } catch {
      if (closed) return
      hint = '无法打开键盘，请重试'
    }
    phase = 'idle'
    display()
  }

  async function load(ssid, password) {
    if (closed || (!ssid && phase !== 'idle')) return
    phase = ssid ? 'connecting' : 'scanning'
    panel.dataset.phase = phase
    back.disabled = false
    scan.disabled = true
    showStatus(ssid ? '正在连接' : '正在扫描', ssid, '')
    const box = el('div', 'kb-notice')
    box.append(icon(ssid ? 'wifi' : 'search'), el('span', '', ssid ? '正在验证网络并获取地址，可返回，音响会继续连接' : '正在查找附近网络…'))
    nearby.replaceChildren(box)
    try {
      const request = ssid ? host.call('wifi.connect', { ssid, password }) : host.call('wifi.list')
      password = ''
      const state = await request
      if (closed) return
      networks = state.networks.filter(n => n.ssid)
      active = state.connected || networks.find(n => n.connected)?.ssid || ''
      networks.sort((a, b) => Number(b.ssid === active) - Number(a.ssid === active))
      hint = state.hint || (ssid && ssid !== active ? '连接未完成，请检查密码和信号' : '')
      page = 0
      phase = 'idle'
      display()
    } catch {
      if (closed) return
      phase = 'idle'
      panel.dataset.phase = 'error'
      back.disabled = scan.disabled = false
      showStatus('连接状态未知', '', ssid ? '未能确认连接结果，请重新扫描' : '请稍后重新扫描')
      box.replaceChildren(icon('refresh'), el('span', '', ssid ? '连接未完成' : '暂时无法扫描网络'),
        el('span', 'kb-note', ssid ? '请检查密码和信号后再试' : '无线服务可能正在启动'))
    }
  }

  load()
  return () => {
    closed = true
    panel.remove()
  }
}
