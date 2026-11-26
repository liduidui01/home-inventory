function padded(number: number) {
  return ('0' + number).slice(-2)
}

export function localDay(date: Date) {
  return date.getFullYear() + '-' + padded(date.getMonth() + 1) + '-' + padded(date.getDate())
}

export function dateOnDay(day: string) {
  const [year, month, number] = day.split('-').map(Number)
  return new Date(year, month - 1, number, 12)
}

export function monthOf(date: Date) {
  return new Date(date.getFullYear(), date.getMonth(), 1, 12)
}

export function shiftMonth(date: Date, offset: number) {
  return new Date(date.getFullYear(), date.getMonth() + offset, 1, 12)
}

export function shiftDay(date: Date, offset: number) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + offset, 12)
}

export function monthDays(month: Date) {
  const start = monthOf(month)
  const first = shiftDay(start, -start.getDay())
  return Array.from({ length: 42 }, (_, index) => {
    const date = shiftDay(first, index)
    return { key: localDay(date), date, inMonth: date.getMonth() === start.getMonth() }
  })
}

export const dayLabel = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'long', day: 'numeric' })
export const fullDayLabel = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric', month: 'long', day: 'numeric', weekday: 'long',
})
