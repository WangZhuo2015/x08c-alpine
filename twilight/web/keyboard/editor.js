import { button, el } from './ui.js'

const modes = {
  text: ['写消息', '给 Muse 发消息', '发送', 'send'],
  music: ['Apple Music', '输入歌曲、艺人、专辑或歌单名', '搜索', 'search'],
  search: ['搜索聊天', '输入关键词', '搜索', 'search'],
  password: ['Wi-Fi 密码', '请输入网络密码', '连接', 'check']
}
const letters = ['qwertyuiop', 'asdfghjkl', 'zxcvbnm']
const symbols = [
  ['!@#$%^&*()', '-_=+[]{}<>', '~`|\\/:;"\'?'],
  [',.，。！？、：；…', '（）《》“”【】·—', '「」『』￥％＆～＋－']
]
const digits = '1234567890'
const perPage = 6
const count = s => Array.from(s).length
const sessions = new WeakMap()

function eraseKey(onErase) {
  let timer, held, pointer
  const key = button('退格', () => {
    if (!held) onErase()
    held = false
  }, 'kb-erase', 'erase', true)
  function stop() {
    clearTimeout(timer)
    pointer = null
  }
  key.addEventListener('pointerdown', event => {
    if (event.button !== 0 || pointer != null) return
    pointer = event.pointerId
    key.setPointerCapture(pointer)
    held = false
    timer = setTimeout(function repeat() {
      held = true
      onErase()
      if (pointer != null) timer = setTimeout(repeat, 72)
    }, 420)
  })
  for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
    key.addEventListener(type, e => { if (pointer === e.pointerId) stop() })
  }
  key.addEventListener('contextmenu', e => e.preventDefault())
  return { key, stop }
}

// Only already-entered letters may reach the dictionary. Passwords are never
// assigned to a form control, a DOM attribute, a history object or a cache.
export function edit(root, host, opts = {}) {
  const { mode = 'text', signal } = opts
  if (signal?.aborted) return Promise.resolve(null)
  sessions.get(root)?.()
  const password = mode === 'password'
  const [heading, placeholder, accept, mark] = modes[mode] || modes.text
  const limit = Math.min(opts.maxLength ?? Infinity, password ? 63 : Infinity)
  const panel = el('section', 'kb-ui kb-editor kb-' + mode)
  panel.setAttribute('role', 'dialog')
  panel.setAttribute('aria-modal', 'true')
  panel.setAttribute('aria-label', heading)
  panel.tabIndex = -1
  const field = el(password ? 'div' : 'textarea', 'kb-field')
  const header = el('header', 'kb-header')
  const cancel = button('取消', () => finish(null), 'kb-back', 'back')
  const counter = el('span', 'kb-count')
  const done = button(accept, () => {
    if (ready()) finish(value())
  }, 'kb-done', mark)
  header.append(cancel, el('bdi', 'kb-title', opts.title || heading), counter, done)
  const draft = el('div', 'kb-draft')
  draft.append(field)
  const toolbar = el('div', 'kb-toolbar')
  const context = el('span', 'kb-mode')
  const hint = el('span', 'kb-hint')
  hint.setAttribute('role', 'status')
  const literal = button('原文', () => dispatch('literal'), 'kb-literal')
  const left = button('光标左移', () => dispatch('left'), 'kb-arrow', 'left', true)
  const right = button('光标右移', () => dispatch('right'), 'kb-arrow', 'right', true)
  toolbar.append(context, hint, literal, left, right)
  const strip = el('div', 'kb-strip')
  const board = el('div', 'kb-board')
  panel.append(header, draft, toolbar, strip, board)

  let resolve, closed = false
  const result = new Promise(r => { resolve = r })
  let secret = '', position = 0
  const nativeInput = !!host.local && !password
  let layout = password || nativeInput ? 'en' : 'zh', shift = false
  let raw = '', page = 0, words = [], queryError = false, querying = false
  let committing = false, selectFirst = false, pending = []
  let up, down, mirror
  const erase = eraseKey(() => dispatch('erase'))
  const abort = () => finish(null)
  const value = () => password ? secret : field.value
  const start = () => password ? position : field.selectionStart
  const end = () => password ? position : field.selectionEnd

  function ready() {
    if (closed || raw || committing || count(value()) > limit) return false
    return password ? secret.length >= 8 : !!field.value.trim()
  }

  function finish(answer) {
    if (closed) return
    closed = true
    erase.stop()
    window.removeEventListener('blur', erase.stop)
    signal?.removeEventListener('abort', abort)
    sessions.delete(root)
    secret = raw = ''
    pending = words = []
    if (password) field.replaceChildren()
    else field.value = mirror.textContent = ''
    panel.remove()
    resolve(answer)
  }

  function scrollState() {
    up.disabled = field.scrollTop < 1
    down.disabled = field.scrollTop + field.clientHeight >= field.scrollHeight - 1
  }

  // Browser selection APIs don't consistently scroll a programmatic edit
  // into view. Measure just the prefix when the draft overflows three lines.
  function follow() {
    if (password || closed) return
    if (field.scrollHeight > field.clientHeight) {
      const line = parseFloat(getComputedStyle(field).lineHeight)
      mirror.textContent = field.value.slice(0, end()) + '\u200b'
      const bottom = mirror.offsetHeight
      field.scrollTop = Math.max(bottom - field.clientHeight, Math.min(field.scrollTop, bottom - line))
    }
    scrollState()
  }

  function cursor(pos) {
    if (password) position = pos
    else {
      field.focus({ preventScroll: true })
      field.setSelectionRange(pos, pos)
      follow()
    }
  }

  function updateHint(warning = '') {
    const zh = layout === 'zh'
    context.textContent = raw || (layout === 'symbols' ? '数字符号' :
      zh ? '中文全拼' : shift ? '英文大写' : '英文小写')
    context.classList.toggle('kb-spelling', !!raw)
    let tip = ''
    if (password) tip = '8 至 ' + limit + ' 位，可用英文字母、数字、符号或空格'
    else if (raw) {
      if (queryError) tip = '拼音暂不可用，可点「原文」保留字母'
      else if (words.length > perPage) tip = (page + 1) + ' / ' + Math.ceil(words.length / perPage)
    } else if (zh) tip = '空格选首词，输入 ü 请用 v'
    else if (layout === 'symbols') tip = '轻点「更多」切换符号'
    else tip = '轻点正文移动光标'
    hint.textContent = warning || tip
    hint.classList.toggle('kb-warning', !!warning || queryError)
    literal.hidden = !raw
    left.disabled = !!raw || end() === 0
    right.disabled = !!raw || start() === value().length
  }

  function update(warning) {
    const size = count(value())
    counter.textContent = Number.isFinite(limit) ? size + ' / ' + limit : size + ' 字'
    counter.classList.toggle('kb-warning', size >= limit || (password && size < 8))
    done.disabled = !ready()
    if (password) {
      field.replaceChildren()
      if (size) field.append('●'.repeat(position), el('span', 'kb-caret'), '●'.repeat(size - position))
      else field.append(el('span', 'kb-placeholder', placeholder))
    }
    updateHint(warning || (size > limit ? '请删减至 ' + limit + ' 字以内' : ''))
  }

  function insert(text) {
    if (password && /[^ -~]/.test(text)) return false
    const pos = start()
    const next = value().slice(0, pos) + text + value().slice(end())
    if (text && count(next) > limit) {
      update('最多输入 ' + limit + (password ? ' 位' : ' 字'))
      return false
    }
    if (password) secret = next
    else field.value = next
    cursor(pos + text.length)
    return true
  }

  function keyFor(ch) {
    return button(ch, () => dispatch('char', ch), 'kb-key')
  }

  function showStrip() {
    if (!raw) {
      strip.replaceChildren(...Array.from(digits, keyFor))
      return
    }
    if (!words.length) {
      const message = querying ? '正在查找候选词…' :
        queryError ? '可退格修改拼音，或保留原文后切换英文' : '暂无候选词，继续输入或点「原文」'
      strip.replaceChildren(el('span', 'kb-empty', message))
      return
    }
    const from = page * perPage
    const list = el('div', 'kb-choices')
    words.slice(from, from + perPage).forEach((word, i) => {
      const key = button('', () => dispatch('choose', from + i), 'kb-choice')
      key.append(el('span', '', word))
      list.append(key)
    })
    const prev = button('上一页候选', () => dispatch('page', -1), 'kb-arrow', 'pageLeft', true)
    const next = button('下一页候选', () => dispatch('page', 1), 'kb-arrow', 'pageRight', true)
    prev.disabled = page === 0
    next.disabled = from + perPage >= words.length
    strip.replaceChildren(list, prev, next)
  }

  // At most one lookup in flight. Discard stale responses and query only
  // the latest spelling after fast tapping or a long backspace press.
  async function query() {
    querying = true
    while (raw && !closed) {
      const spelling = raw
      try {
        const result = await host.call('ime.query', { raw: spelling })
        if (closed) return
        if (raw !== spelling) continue
        words = result
      } catch {
        if (closed) return
        if (raw !== spelling) continue
        queryError = true
      }
      break
    }
    querying = false
    if (closed || !raw) return
    showStrip()
    update()
    if (selectFirst) {
      selectFirst = false
      if (words.length) choose(0)
      else flush()
    }
  }

  function spell(text) {
    raw = text
    page = 0
    words = []
    queryError = false
    if (raw && !querying) query()
    showStrip()
    update()
  }

  async function choose(index) {
    const word = words[index]
    if (!word) return
    committing = true
    try {
      const used = await host.call('ime.commit', { raw, index })
      if (closed) return
      if (!Number.isInteger(used) || used <= 0 || used > raw.length) throw new Error()
      committing = false
      if (insert(word)) spell(raw.slice(used).replace(/^'+/, ''))
    } catch {
      if (closed) return
      committing = false
      update('选词失败，请重试或点「原文」')
    }
    flush()
  }

  function flush() {
    while (!closed && !committing && !selectFirst && pending.length) dispatch(...pending.shift())
  }

  function dispatch(action, arg) {
    if (closed) return
    if (committing || selectFirst) {
      if (action !== 'choose' && action !== 'page' && pending.length < 64) pending.push([action, arg])
      return
    }
    if (action === 'erase') {
      if (raw) return spell(raw.slice(0, -1))
      if (start() !== end()) insert('')
      else if (start()) {
        const prev = start() - Array.from(value().slice(0, start())).pop().length
        if (password) {
          secret = secret.slice(0, prev) + secret.slice(position)
          cursor(prev)
        } else {
          field.setSelectionRange(prev, end())
          insert('')
        }
      }
    } else if (action === 'page') {
      page += arg
      showStrip()
    } else if (action === 'choose') return choose(arg)
    else if (action === 'literal') {
      if (raw && insert(raw)) spell('')
      return
    } else if (action === 'char' && layout === 'zh' && /^[a-z']$/.test(arg)) {
      if (raw.length >= 28) return update('拼音已满，请选词或退格')
      if (arg === "'" && (!raw || raw.endsWith("'"))) return
      return spell(raw + arg)
    } else if (raw) {
      if (action === 'char' && arg === ' ') {
        if (words.length) return choose(page * perPage)
        if (querying) {
          selectFirst = true
          return
        }
      }
      return update('请先选词或点「原文」')
    } else if (action === 'left' || action === 'right') {
      if (start() !== end()) cursor(action === 'left' ? start() : end())
      else if (action === 'left' && start()) cursor(start() - Array.from(value().slice(0, start())).pop().length)
      else if (action === 'right' && end() < value().length) cursor(end() + (value().codePointAt(end()) > 65535 ? 2 : 1))
    } else if (action === 'layout' || action === 'shift') {
      if (action === 'layout') {
        layout = arg
        shift = false
      } else shift = !shift
      drawBoard()
    } else if (action === 'char') {
      if (!insert(arg)) return
    }
    update()
  }

  function drawBoard() {
    erase.stop()
    const zh = layout === 'zh', sym = layout === 'symbols'
    const rows = sym ? symbols[Number(shift)] : letters
    const change = (name, target) => button(name, () => dispatch('layout', target), 'kb-switch')
    const lines = rows.map((row, i) => {
      const line = el('div', !sym && i === 1 ? 'kb-row kb-middle' : 'kb-row')
      line.append(...Array.from(!sym && shift ? row.toUpperCase() : row, keyFor))
      if (!sym && i === 2) {
        line.prepend(zh ? button("分音  '", () => dispatch('char', "'"), 'kb-switch') :
          button(shift ? '小写' : '大写', () => dispatch('shift'), 'kb-switch', 'shift'))
        line.append(erase.key)
      }
      return line
    })
    const bottom = el('div', 'kb-row kb-bottom')
    const space = button('空格', () => dispatch('char', ' '), 'kb-space')
    if (sym) {
      if (!password) bottom.append(change('中文', 'zh'))
      bottom.append(change('英文', 'en'))
      if (!password) bottom.append(button('更多', () => dispatch('shift'), 'kb-switch'))
      bottom.append(keyFor(','), space, keyFor('.'), erase.key)
    } else {
      if (!password) bottom.append(zh ? change('英文', 'en') : change('中文', 'zh'))
      bottom.append(change('123 #+', 'symbols'), keyFor(zh ? '，' : ','), space,
        keyFor(zh ? '。' : '.'), keyFor(zh ? '？' : '?'))
      if (!password) bottom.append(button('换行', () => dispatch('char', '\n'), 'kb-switch', 'enter'))
    }
    board.replaceChildren(...lines, bottom)
  }

  if (!password) {
    field.placeholder = placeholder
    field.setAttribute('aria-label', heading)
    field.setAttribute('inputmode', nativeInput ? 'text' : 'none')
    field.setAttribute('autocomplete', 'off')
    field.setAttribute('autocorrect', 'off')
    field.setAttribute('autocapitalize', 'none')
    field.spellcheck = false
    field.value = opts.initial || ''
    if (nativeInput) field.addEventListener('input', () => update())
    field.addEventListener('beforeinput', e => {
      if (!nativeInput || raw || committing) e.preventDefault()
    })
    field.addEventListener('drop', e => e.preventDefault())
    field.addEventListener('paste', e => {
      e.preventDefault()
      const pasted = e.clipboardData.getData('text/plain')
      if (pasted && !raw && !committing && insert(pasted)) update()
    })
    field.addEventListener('select', () => updateHint())
    field.addEventListener('click', () => updateHint())
    field.addEventListener('scroll', scrollState)
    mirror = el('div', 'kb-mirror')
    mirror.setAttribute('aria-hidden', 'true')
    up = button('正文上翻', () => { field.scrollTop -= field.clientHeight }, '', 'up', true)
    down = button('正文下翻', () => { field.scrollTop += field.clientHeight }, '', 'down', true)
    const pager = el('div', 'kb-pager')
    pager.append(up, down)
    draft.append(mirror, pager)
  }

  panel.addEventListener('mousedown', e => {
    if (e.target.closest('button')) e.preventDefault()
  })
  panel.addEventListener('keydown', e => {
    if (nativeInput && e.target === field && !raw && !committing && e.key !== 'Escape') return
    if (e.altKey || e.metaKey || e.ctrlKey || e.isComposing) return
    if (e.target.closest('button') && ['Enter', ' '].includes(e.key)) return
    if (e.key === 'Escape') abort()
    else if (e.key === 'Backspace') dispatch('erase')
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') dispatch(e.key === 'ArrowLeft' ? 'left' : 'right')
    else if (e.key === 'Enter' && !password) dispatch('char', raw ? ' ' : '\n')
    else if (/^[ -~]$/.test(e.key)) dispatch('char', e.key)
    else return
    e.preventDefault()
    e.stopPropagation()
  })
  window.addEventListener('blur', erase.stop)
  signal?.addEventListener('abort', abort, { once: true })
  sessions.set(root, abort)
  drawBoard()
  showStrip()
  root.append(panel)
  if (password) panel.focus({ preventScroll: true })
  else cursor(field.value.length)
  update()
  return result
}
