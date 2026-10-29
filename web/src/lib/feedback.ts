import { customRef, onBeforeUnmount } from 'vue'

/** Restart the lifetime even when two consecutive operations use the same text. */
export function useSuccessMessage(duration = 3000) {
  let value = ''
  let timer: ReturnType<typeof setTimeout> | undefined
  const message = customRef<string>((track, trigger) => ({
    get() { track(); return value },
    set(next) {
      if (timer !== undefined) clearTimeout(timer)
      value = next
      trigger()
      if (next) timer = setTimeout(() => { value = ''; timer = undefined; trigger() }, duration)
    },
  }))
  onBeforeUnmount(() => { if (timer !== undefined) clearTimeout(timer) })
  return message
}
