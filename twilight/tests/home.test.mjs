import assert from 'node:assert/strict'
import test from 'node:test'
import { dialAt, progressAt } from '../web/home/clock.js'

test('Shanghai date and weekday change together at local midnight', () => {
  const midnight = Date.UTC(2026, 11, 31, 16)
  assert.deepEqual(dialAt(midnight - 1, false), {
    face: '2359', date: '12 月 31 日', weekday: '星期四', period: '', delay: 1,
  })
  assert.deepEqual(dialAt(midnight, false), {
    face: '0000', date: '1 月 1 日', weekday: '星期五', period: '', delay: 60000,
  })
})

test('12-hour display distinguishes noon from midnight and handles leap day', () => {
  const midnight = Date.UTC(2024, 1, 28, 16)
  const at = n => dialAt(midnight + n * 3600000, true)
  assert.equal(at(0).date, '2 月 29 日')
  for (const [hour, face, period] of [[0,'1200','上午'],[11,'1100','上午'],[12,'1200','下午'],[13,'0100','下午']]) {
    assert.equal(at(hour).face, face)
    assert.equal(at(hour).period, period)
  }
})

test('only active playback advances, stopping visual updates at the end', () => {
  const track = { status: 'Playing', position: 59.25, length: 120 }
  assert.deepEqual(progressAt(track, 750), { position: '1:00', duration: '2:00', fraction: .5, delay: 1000 })
  assert.equal(progressAt(track, 0).delay, 750)
  assert.deepEqual(progressAt(track, 72000), { position: '2:00', duration: '2:00', fraction: 1, delay: Infinity })
  for (const status of ['Paused', 'Stopped']) {
    const paused = progressAt({ ...track, status }, 3000)
    assert.equal(paused.position, '0:59')
    assert.equal(paused.delay, Infinity)
  }
})

test('no timing is invented for incomplete or invalid tracks', () => {
  for (const [position, length] of [[null, 180], [-1, 12], [3, Infinity], [3, 0], [0, null]]) {
    assert.equal(progressAt({ position, length }, 0), null)
  }
  assert.equal(progressAt(null, 0), null)
})
