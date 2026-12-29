const marks = {
  back: 'M20 12H4m7-7-7 7 7 7',
  pageLeft: 'M12 5l-7 7 7 7M20 5l-7 7 7 7',
  pageRight: 'M4 5l7 7-7 7M12 5l7 7-7 7',
  left: 'm15 5-7 7 7 7',
  right: 'm9 5 7 7-7 7',
  up: 'm5 15 7-7 7 7',
  down: 'm5 9 7 7 7-7',
  shift: 'M12 3 2 14h6v7h8v-7h6Z',
  erase: 'M9 5h13v14H9l-7-7Zm3 4 6 6m0-6-6 6',
  enter: 'M21 5v10H3m5-5-5 5 5 5',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  check: 'm4 12 5 5L20 6',
  refresh: 'M21 4v6h-6M3 20v-6h6M4 9a8.5 8.5 0 0 1 16.6.5M20 15a8.5 8.5 0 0 1-16.6-.5',
  lock: 'M5 10h14v11H5Zm3 0V7a4 4 0 0 1 8 0v3m-4 5v2',
  wifi: 'M2 8q10-9 20 0M5 12q7-6.5 14 0M8 16q4-4 8 0M12 20h.01',
  send: 'M12 21V3m-7 7 7-7 7 7'
}

export function el(tag, cls, text) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  if (text != null) node.textContent = text
  return node
}

export function icon(name, level) {
  const ns = 'http://www.w3.org/2000/svg'
  const svg = document.createElementNS(ns, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('aria-hidden', 'true')
  const paths = marks[name].split(/(?=M)/)
  paths.forEach((d, i) => {
    const path = document.createElementNS(ns, 'path')
    path.setAttribute('d', d)
    if (level != null && level < [76, 51, 26, 0][i]) path.setAttribute('opacity', '.24')
    svg.append(path)
  })
  return svg
}

export function button(label, action, cls = '', mark = '', iconOnly = false) {
  const node = el('button', cls)
  node.type = 'button'
  if (mark) node.append(icon(mark))
  if (iconOnly) node.setAttribute('aria-label', label)
  else node.append(label)
  node.addEventListener('click', action)
  return node
}
