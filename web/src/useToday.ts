import { onBeforeUnmount, onMounted, ref } from 'vue'
import { localDay } from './calendar'

/** The app may stay open overnight or resume after the system clock changes. */
export function useToday() {
  const today = ref(localDay(new Date()))
  let timer: ReturnType<typeof setTimeout>
  function sync() {
    clearTimeout(timer)
    const now = new Date()
    today.value = localDay(now)
    const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1)
    timer = setTimeout(sync, midnight.getTime() - now.getTime())
  }
  onMounted(() => {
    sync()
    document.addEventListener('visibilitychange', sync)
    window.addEventListener('pageshow', sync)
  })
  onBeforeUnmount(() => {
    clearTimeout(timer)
    document.removeEventListener('visibilitychange', sync)
    window.removeEventListener('pageshow', sync)
  })
  return today
}
