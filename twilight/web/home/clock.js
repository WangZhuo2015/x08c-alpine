const two = n => String(n).padStart(2, '0')
const elapsed = seconds => `${Math.floor(seconds / 60)}:${two(Math.floor(seconds % 60))}`

// The embedded image need not have an IANA time zone database. Shanghai is UTC+8.
export function dialAt(now, twelve) {
  const local = new Date(now + 8 * 3600000)
  const hour = local.getUTCHours()
  return {
    face: two(twelve ? hour % 12 || 12 : hour) + two(local.getUTCMinutes()),
    date: `${local.getUTCMonth() + 1} 月 ${local.getUTCDate()} 日`,
    weekday: '星期' + '日一二三四五六'[local.getUTCDay()],
    period: twelve ? (hour < 12 ? '上午' : '下午') : '',
    delay: 60000 - now % 60000,
  }
}

export function progressAt(music, deltaMs) {
  if (!music || !Number.isFinite(music.position) || music.position < 0 ||
      !Number.isFinite(music.length) || music.length <= 0) return null
  const playing = music.status === 'Playing'
  const pos = Math.min(music.length, music.position + (playing ? deltaMs / 1000 : 0))
  return {
    position: elapsed(pos),
    duration: elapsed(music.length),
    fraction: pos / music.length,
    delay: playing && pos < music.length ? 1000 - (pos * 1000) % 1000 : Infinity,
  }
}
