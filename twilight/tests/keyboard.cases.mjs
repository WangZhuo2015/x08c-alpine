// Also runs in a WebView, with the real stylesheet and a 1280 × 800 root.
import { edit, mount } from '../web/keyboard/index.js'

function check(condition, detail) {
  if (!condition) throw new Error(detail)
}
const settle = async () => { for (let i = 0; i < 8; i++) await Promise.resolve() }

export async function keyboardCases(root, inspect = () => {}) {
  const all = selector => [...root.querySelectorAll(selector)]
  const first = selector => all(selector)[0]
  const find = label => all('button').find(b => !b.hidden && (b.getAttribute('aria-label') || b.textContent) === label)
  const tap = (...keys) => keys.forEach(key => {
    const ctrl = find(key)
    check(ctrl && !ctrl.disabled, 'Missing or disabled key ' + key)
    ctrl.click()
  })
  const text = () => first('textarea').value
  const calls = []
  const host = {
    async call(op, { raw, index }) {
      calls.push(op)
      if (op === 'ime.commit') return index === 1 ? 2 : raw.length
      check(op === 'ime.query' && /^[a-z']+$/.test(raw), 'query format')
      if (raw === 'x') throw Error('private error')
      if (raw === 'hao') return ['好', '号']
      if (raw === "ni'hao") return ['你好', '你', '泥', '拟', '妮', '尼', '逆']
      return ['你']
    }
  }
  let task = edit(root, host, { initial: '早安🌙' })
  await inspect('editor')
  tap('退格', '光标左移', 'n', 'i', "分音  '", 'h', 'a', 'o')
  await settle()
  check(find('发送').disabled && find('你好'), 'stale result ignored')
  await inspect('candidates')
  tap('下一页候选')
  check(!find('你好') && find('逆'), 'candidate pages')
  tap('上一页候选', '你', '空格', '。')
  await settle()
  check(text() === '早你好。安', 'prefix, apostrophe and queued keystrokes')
  tap('英文', '大写', 'M', '小写', 'u', 's', 'e', '123 #+', '!', '更多', '《', '中文', '换行', '发送')
  check(await task === '早你好。Muse!《\n安' && !first('.kb-ui'), 'mixed text and cleanup')

  task = edit(root, host, { mode: 'music', maxLength: 2 })
  tap('x')
  await settle()
  check(!root.textContent.includes('private error'), 'dictionary errors stay private')
  tap('原文', '1', '2', '搜索')
  check(await task === 'x1', 'fallback and length')
  task = edit(root, host, { mode: 'search', initial: '一二三四\n'.repeat(100) })
  await inspect('long')
  const area = first('textarea')
  if (area.clientHeight) {
    const last = area.scrollHeight - area.clientHeight
    check(last > 0 && area.scrollTop === last, 'follow last line')
    tap('正文上翻')
    check(area.scrollTop === last - area.clientHeight, 'page up')
    tap('光标左移', '光标右移')
    check(area.scrollTop === last, 'resume following cursor')
  }
  first('textarea').setSelectionRange(1, 3)
  tap('n', '空格', '。')
  await settle()
  check(text().startsWith('一你。四'), 'selection and fast space before query returns')
  tap('搜索')
  check((await task).length === 500, 'long text')

  const abort = new AbortController()
  let reply
  task = edit(root, { call: () => new Promise(r => { reply = r }) }, { signal: abort.signal })
  tap('n')
  abort.abort()
  reply(['你'])
  check(await task === null && !first('.kb-editor'), 'abort late response')

  task = edit(root, { call: async op => op === 'ime.query' ? ['你'] : 0 }, { initial: '保留' })
  tap('n', 'i', '空格')
  await settle()
  check(find('发送').disabled && text() === '保留', 'invalid commit does not corrupt draft')
  tap('原文', '发送')
  check(await task === '保留ni', 'recover failed commit')

  const before = calls.length
  task = edit(root, host, { mode: 'password', initial: 'IGNORED' })
  check(!find('中文') && !first('textarea') && !first('input') && find('连接').disabled, 'no login field')
  tap('a', 'b', 'c', '大写', 'D', 'E', 'F', '1')
  check(find('连接').disabled, 'WPA minimum')
  tap('123 #+', '$', '空格', '光标左移', '\\')
  await inspect('password')
  check(!root.textContent.includes('abcDEF') && calls.length === before, 'no password echo or lookup')
  tap('连接')
  check(await task === 'abcDEF1$\\ ', 'preserve spaces and symbols')
  task = edit(root, host, { mode: 'password' })
  const available = new Set()
  const collect = () => all('.kb-key').forEach(b => available.add(b.textContent))
  collect()
  tap('大写')
  collect()
  tap('123 #+')
  collect()
  for (let n = 33; n < 127; n++) check(available.has(String.fromCharCode(n)), 'missing ASCII code ' + n)
  tap('英文')
  tap(...'w'.repeat(64))
  check(first('.kb-count').textContent === '63 / 63', 'password maximum')
  await inspect('full')
  tap('取消')
  check(await task === null, 'password cancel')

  const secure = { ssid: '<b>实验网络</b>', signal: 87, secure: true, supported: true }
  const open = { ...secure, ssid: '访客', signal: 43, secure: false }
  const binary = 'HEX  ' + 'ff '.repeat(31) + 'fe'
  const networks = [secure, open, { ...secure, ssid: '暂不支持', supported: false },
    { ...secure, ssid: '天台' }, { ...secure, ssid: '空格 ' }, { ...secure, ssid: binary },
    { ...secure, ssid: '当前连接' }]
  const state = { connected: '当前连接', hint: '', networks }
  const requests = []
  let route
  const wifi = {
    call: (op, args) => new Promise((resolve, reject) => requests.push({ op, args, resolve, reject })),
    edit: opts => edit(root, host, opts),
    go: where => { route = where }
  }
  const dispose = mount(root, wifi, { returnTo: 'muse' })
  check(requests[0].op === 'wifi.list', 'initial scan')
  requests.shift().resolve(state)
  await settle()
  const rows = () => all('.kb-network')
  check(!first('b') && rows()[0].disabled && rows()[3].disabled && rows().length === 5, 'safe network list')
  await inspect('wifi')
  tap('下一页')
  check(rows().length === 2 && rows()[0].textContent.includes('HEX'), 'trailing space identity')
  const hex = all('.kb-hex')
  check(hex.length === 2 && hex[1].textContent === binary, 'full binary SSID')
  await inspect('binary')
  tap('上一页')
  rows()[2].click()
  check(!requests.length, 'no automatic open connection')
  tap('取消')
  rows()[1].click()
  tap('取消')
  await settle()
  check(!requests.length, 'no connection after cancelling password')
  rows()[1].click()
  tap(...'12345678')
  check(!requests.length, 'await explicit connect')
  tap('连接')
  await settle()
  const connect = requests.shift()
  check(connect.op === 'wifi.connect' && connect.args.ssid === secure.ssid &&
    connect.args.password === '12345678' && !requests.length, 'single exact connection')
  connect.resolve({ ...state, connected: secure.ssid, hint: '正在等待 IP 地址' })
  await settle()
  check(root.textContent.includes('正在等待 IP 地址'), 'server hint')
  rows()[1].click()
  tap('连接')
  check(requests[0].args.password === '', 'open network confirmation')
  requests.shift().reject(Error('private error'))
  await settle()
  check(!root.textContent.includes('private error') && find('重新扫描'), 'connection failure')
  tap('重新扫描')
  requests.shift().resolve({ connected: '', networks: [], hint: '' })
  await settle()
  check(root.textContent.includes('没有找到') && find('重新扫描'), 'empty scan')
  tap('重新扫描', '返回')
  dispose()
  requests.shift().resolve(state)
  await settle()
  check(route === 'muse' && !first('.kb-ui'), 'route and pending scan teardown')

  let complete
  const leave = mount(root, { ...wifi, edit: () => new Promise(r => { complete = r }) })
  requests.shift().resolve(state)
  await settle()
  rows()[1].click()
  leave()
  complete('12345678')
  await settle()
  check(!requests.length && !first('.kb-ui'), 'no stale connection after route change')
}
