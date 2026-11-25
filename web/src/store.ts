import { computed, ref, shallowRef } from 'vue'
import {platformFetch,isAndroid,saveNativeFile} from './platform'
import type { State } from './types'

// Snapshots are replaced as a whole; forms keep independent drafts.
export const state = shallowRef<State>({
  items: [], metadata: [], reminders: [], lists: [], members: [], units: [],
  current_member_id: 1, family_name: '我的家', reminder_days: 7, demo: false,
})
export const loading = ref(true)
export const ready = ref(false)
export const refreshing = ref(false)
export const loadError = ref('')
export const pendingWrites = ref(0)
export const businessRevision = ref(0)

let mutationEpoch = 0
let generation = 0
let completedEpoch = -1
let etag: string | null = null
interface StateRequest {
  epoch: number
  controller: AbortController
  promise: Promise<void>
}
let activeRequest: StateRequest | undefined

function connectionMessage(error: unknown): string {
  return error instanceof TypeError
    ? '暂时无法连接本机服务，请稍后重试。'
    : error instanceof Error ? error.message : '操作失败，请重试。'
}

// Keep business error identity for recoverable operations such as AI receipts.
// Existing callers still receive an Error with the same user-facing message.
export class ApiError extends Error {
  constructor(message:string, public readonly status:number, public readonly code?:string) {
    super(message); this.name='ApiError'
  }
}

export async function api<T = Record<string, unknown>>(
  path: string, method = 'GET', body?: unknown,
): Promise<T> {
  const encoded = body === undefined ? undefined : JSON.stringify(body)
  const readOnlyPost = method === 'POST' && ['/imports/preview','/household-import/preview','/ai/actions/preview','/ai/query','/ai/household/query','/ai/household/preview'].includes(path)
  const changesData = method !== 'GET' && method !== 'HEAD' && !readOnlyPost
  if (changesData) pendingWrites.value++
  try {
    const response = await platformFetch('/api/v1' + path, {
      method, credentials: 'same-origin', cache: 'no-store',
      headers: encoded === undefined ? {} : { 'Content-Type': 'application/json' },
      body: encoded,
    })
    const data = await response.json().catch(() => { throw new Error('服务返回了无法识别的内容，请刷新确认后重试。') })
    if (!response.ok) throw new ApiError(typeof data?.error === 'string' ? data.error : '操作失败，请重试。',response.status,typeof data?.code==='string'?data.code:undefined)
    if (changesData) { mutationEpoch++; businessRevision.value++ }
    return data as T
  } catch (error) {
    if(error instanceof ApiError)throw error
    throw new Error(connectionMessage(error))
  } finally {
    if (changesData) pendingWrites.value--
  }
}

function readState(background: boolean): Promise<void> {
  // Focus and timer events share a read. Successful writes invalidate older reads.
  if (background && (pendingWrites.value > 0 || document.hidden)) return Promise.resolve()
  if (activeRequest?.epoch === mutationEpoch) return activeRequest.promise
  activeRequest?.controller.abort()

  const token = ++generation
  const epoch = mutationEpoch
  const controller = new AbortController()
  const request = { epoch, controller } as StateRequest
  let timedOut = false
  const timeout = window.setTimeout(() => { timedOut = true; controller.abort() }, 15000)
  refreshing.value = true
  if (!ready.value) loading.value = true

  request.promise = Promise.resolve().then(async () => {
    try {
      const response = await platformFetch('/api/v1/state', {
        credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
        headers: etag ? { 'If-None-Match': etag } : {},
      })
      if (token !== generation || epoch !== mutationEpoch) return
      if (response.status === 304) {
        if (!ready.value) { etag = null; throw new Error('暂时没有读取到家庭数据，请重试。') }
      } else {
        const data = await response.json().catch(() => ({ error: '服务返回了无法识别的内容，请重试。' }))
        if (token !== generation || epoch !== mutationEpoch) return
        if (!response.ok) throw new Error(data.error || '读取失败，请重试。')
        if (!Array.isArray(data.items) || !Array.isArray(data.metadata) || !Array.isArray(data.lists)) {
          throw new Error('家庭数据格式不完整，请重试。')
        }
        const incomingTag = response.headers.get('ETag')
        // Unchanged reads preserve snapshot identity and do not rerender lists.
        if (!ready.value || !incomingTag || incomingTag !== etag) state.value = data as State
        etag = incomingTag
      }
      ready.value = true
      loadError.value = ''
    } catch (error) {
      if (token !== generation || epoch !== mutationEpoch) return
      if (controller.signal.aborted && !timedOut) return
      loadError.value = timedOut ? '读取时间较长，请检查本机服务后重试。' : connectionMessage(error)
    } finally {
      window.clearTimeout(timeout)
      if (activeRequest === request) {
        completedEpoch = epoch
        activeRequest = undefined
        refreshing.value = false
        loading.value = false
      }
    }
  })
  activeRequest = request
  return request.promise
}

export async function load(): Promise<void> {
  let pending = readState(false)
  for (;;) {
    await pending
    // A second, successful checklist change may have superseded this read.
    // Let both callers finish after the latest snapshot instead of briefly
    // reverting the first caller's optimistic checkbox.
    if (activeRequest) {
      pending = activeRequest.promise
    } else if (completedEpoch < mutationEpoch) {
      pending = readState(false)
    } else return
  }
}
export const refreshState = (): Promise<void> => readState(true)
// Native sync writes outside api(); an older in-flight read must not win afterward.
export function reloadAfterExternalChange():Promise<void>{mutationEpoch++;businessRevision.value++;etag=null;return load()}
export const currentMember = computed(() => state.value.members.find(m => m.id === state.value.current_member_id)?.name || '我')
export const messageOf = (error: unknown): string => connectionMessage(error)

export class DownloadCancelled extends Error {constructor(){super('已取消保存')}}

export async function download(content: string, name: string, type = 'application/json') {
  if(isAndroid){const result=await saveNativeFile(content,name,type);if(!result.saved)throw new DownloadCancelled();return}
  const url = URL.createObjectURL(new Blob([content], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function daysText(days: number | null) {
  return days === null ? '无到期日' : days < 0 ? `已过期 ${-days} 天` : days === 0 ? '今天到期' : `还有 ${days} 天`
}
export const dateText = (date: string | null) => date || '未填写'
export const today = () => new Date().toLocaleDateString('sv-SE')
