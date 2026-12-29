import test from 'node:test'
import assert from 'node:assert/strict'
import { keyboardCases } from './keyboard.cases.mjs'
import { edit } from '../web/keyboard/index.js'

// Tiny event/selection surface for Node. The shared cases also run unmodified
// in a real WebView. Layout, native focus and scrolling require the latter.
class Element extends EventTarget {
  constructor(tag) {
    super()
    this.tag = tag
    this.children = []
    this.className = ''
    this.dataset = {}
    this.attrs = {}
    this.classList = {
      add: name => { this.className += ' ' + name },
      toggle: (name, on) => {
        this.className = this.className.split(' ').filter(c => c !== name).join(' ')
        if (on) this.classList.add(name)
      }
    }
  }
  set textContent(str) { this.replaceChildren(str) }
  get textContent() { return this.children.map(c => c.textContent ?? c).join('') }
  setAttribute(name, str) { this.attrs[name] = str }
  getAttribute(name) { return this.attrs[name] }
  setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b }
  setPointerCapture() {}
  focus() {}
  click() { if (!this.disabled) this.dispatchEvent(new Event('click')) }
  append(...items) {
    for (const item of items) {
      if (item instanceof Element) { item.remove(); item.parent = this }
      this.children.push(item)
    }
  }
  prepend(...items) { this.replaceChildren(...items, ...this.children) }
  replaceChildren(...items) { this.children = []; this.append(...items) }
  remove() {
    if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this)
    this.parent = null
  }
  querySelectorAll(selector) {
    const items = []
    for (const child of this.children) {
      if (!(child instanceof Element)) continue
      if (child.tag === selector || child.className.split(' ').some(name => '.' + name === selector)) items.push(child)
      items.push(...child.querySelectorAll(selector))
    }
    return items
  }
}

globalThis.window = new EventTarget()
globalThis.document = { createElement: tag => new Element(tag), createElementNS: (_, tag) => new Element(tag) }

test('touch keyboard, async pinyin, passwords, Wi-Fi confirmation and cleanup', async () => {
  await keyboardCases(new Element('div'))
})

test('held erase stops on release, focus loss and teardown', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const root = new Element('div')
  const control = new AbortController()
  const output = edit(root, {}, { signal: control.signal, initial: '0123456789' })
  const [erase] = root.querySelectorAll('.kb-erase')
  const [field] = root.querySelectorAll('textarea')
  const pointer = type => erase.dispatchEvent(Object.assign(new Event(type), { pointerId: 2, button: 0 }))
  pointer('pointerdown')
  t.mock.timers.tick(420)
  t.mock.timers.tick(72)
  pointer('pointerup')
  erase.click()
  t.mock.timers.tick(1000)
  assert.equal(field.value, '01234567')
  pointer('pointerdown')
  window.dispatchEvent(new Event('blur'))
  t.mock.timers.tick(500)
  assert.equal(field.value, '01234567')
  pointer('pointerdown')
  control.abort()
  t.mock.timers.tick(1000)
  assert.equal(await output, null)
  assert.equal(field.value, '')
  assert.equal(root.children.length, 0)
})
