// All paths are local artwork. No content from the host is part of the markup.
const paths = {
  dusk: 'M2 16h28M6 20h20M11 24h10M7 16a9 9 0 0 1 18 0M16 2v1M4 6l1 1M28 6l-1 1',
  wifi: 'M2 11q14-13 28 0M7 16q9-9 18 0M12 21q4-4 8 0M16 26v.2',
  offline: 'M3 3l26 26M3 11l2-1.6M12 6q10-2 18 5M7 16q2-2 4-2.8M19 12.5q3 .5 6 3.5M12 21q4-4 8 0M16 26v.2',
  moon: 'M27.4 20.4A12 12 0 0 1 11.6 4.6a12 12 0 1 0 15.8 15.8ZM23 4v7m-3.5-3.5h7',
  sun: 'M22.5 16a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0ZM16 2v3m0 22v3M2 16h3m22 0h3M6 6l2 2m16 16 2 2M6 26l2-2M24 8l2-2',
  gear: 'M13 3h6l1 3.5 2.5 1.4 3.5-1 3 5.2-2.6 2.6v2.6L29 20l-3 5.1-3.5-1-2.5 1.4-1 3.5h-6l-1-3.5-2.5-1.4-3.5 1L3 20l2.6-2.7v-2.6L3 12l3-5.1 3.5 1L12 6.5ZM21 16a5 5 0 1 1-10 0 5 5 0 0 1 10 0Z',
  audio: 'M4 12h5l7-6v20l-7-6H4ZM21 11q4 5 0 10m4-14q8 9 0 18',
  muted: 'M4 12h5l7-6v20l-7-6H4ZM22 13l6 6m0-6-6 6',
  minus: 'M7 16h18',
  plus: 'M7 16h18M16 7v18',
  clock: 'M29 16a13 13 0 1 1-26 0 13 13 0 0 1 26 0ZM16 8v9l6 3',
  expand: 'M4 12V5h7m10 0h7v7m0 8v7h-7m-10 0H4v-7',
  back: 'M13 6 3 16l10 10M3 16h25',
  right: 'M12 8l8 8-8 8',
  wave: 'M3 13v6M9.5 8v16M16 3v26M22.5 10v12M29 13v6',
  muse: 'M17 4H12a9 9 0 0 0-9 9v3a9 9 0 0 0 5 8v5l7-4h4a9 9 0 0 0 9-9v-1M10 14v2m5-5v8m5-6v4M26 2q0 5 5 5-5 0-5 5 0-5-5-5 5 0 5-5Z',
  camera: 'M7 7h10q4 0 4 4v10q0 4-4 4H7q-4 0-4-4V11q0-4 4-4ZM21 14l8-5v14l-8-5M8 12h3',
  music: 'M12 23V8l15-4v15M12 13l15-4M12 23a4.5 3.6-20 1 1-8.5 3a4.5 3.6-20 1 1 8.5-3ZM27 19a4.5 3.6-20 1 1-8.5 3a4.5 3.6-20 1 1 8.5-3Z',
  previous: 'M7 6v20M25 6 10 16l15 10Z',
  next: 'M25 6v20M7 6l15 10L7 26Z',
  play: 'M9 5v22l17-11Z',
  pause: 'M9 6h4v20H9zM19 6h4v20h-4z',
}

export function icon(name) {
  return `<svg class="h-icon h-${name}" viewBox="0 0 32 32" aria-hidden="true">
    <path d="${paths[name]}"/></svg>`
}

// Tabular numerals keep the dial stable even on a minimal system font set.
// Each glyph occupies 108 × 172 with an 8-unit stroke margin.
export const digits = [
  'M54 8C24 8 10 31 10 66V106C10 141 24 164 54 164S98 141 98 106V66C98 31 84 8 54 8Z',
  'M21 37L62 9V163',
  'M11 48C15 23 31 8 55 8C80 8 97 23 97 46C97 67 81 83 62 103L10 162H100',
  'M13 31C23 15 37 8 55 8C80 8 95 23 95 43C95 67 76 81 52 81H43H53C80 81 99 94 99 120C99 146 80 164 53 164C32 164 17 156 8 139',
  'M78 163V9H74L7 116H102',
  'M94 10H24L16 83C26 75 39 70 54 70C80 70 99 87 99 116C99 145 80 164 53 164C32 164 17 155 9 139',
  'M88 15C81 10 71 8 60 8C23 8 10 45 10 96V115C10 144 28 164 54 164S99 144 99 116S81 68 55 68S10 88 10 115',
  'M8 10H99L33 163',
  'M54 79C31 79 14 63 14 43C14 23 31 8 54 8S94 23 94 43C94 63 77 79 54 79S8 96 8 121S27 164 54 164S100 146 100 121S77 79 54 79Z',
  'M20 157C27 162 37 164 48 164C85 164 98 127 98 76V57C98 28 80 8 54 8S9 28 9 56S27 104 53 104S98 84 98 57',
]

export const dial = `<svg class="h-time" viewBox="0 0 558 172" aria-hidden="true">
  <path/><path transform="translate(132 0)"/>
  <circle cx="279" cy="59" r="10"/><circle cx="279" cy="117" r="10"/>
  <path transform="translate(318 0)"/><path transform="translate(450 0)"/>
</svg>`
