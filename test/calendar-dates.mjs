import assert from 'node:assert/strict'
import { dateOnDay, localDay, monthDays, monthOf, shiftDay, shiftMonth } from '../web/src/calendar.ts'

const leap = monthDays(dateOnDay('2024-02-29'))
assert.equal(leap.length, 42)
assert.equal(leap[0].date.getDay(), 0)
assert.equal(leap.filter(day => day.inMonth).length, 29)
assert.equal(leap.find(day => day.key === '2024-02-29').inMonth, true)
assert.equal(monthDays(dateOnDay('2025-02-01')).filter(day => day.inMonth).length, 28)
assert.equal(localDay(shiftMonth(dateOnDay('2026-12-31'), 1)), '2027-01-01')
assert.equal(localDay(shiftMonth(dateOnDay('2027-01-31'), -1)), '2026-12-01')
assert.equal(localDay(shiftDay(dateOnDay('2026-03-08'), 1)), '2026-03-09')
assert.equal(localDay(shiftDay(dateOnDay('2026-11-01'), -1)), '2026-10-31')
assert.equal(localDay(new Date(2026, 10, 1, 0, 3)), '2026-11-01')
assert.equal(localDay(monthOf(new Date(2026, 10, 30, 23, 59))), '2026-11-01')
console.log('Calendar dates verified in ' + Intl.DateTimeFormat().resolvedOptions().timeZone)
