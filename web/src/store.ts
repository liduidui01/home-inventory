import type { JSONContent } from '@tiptap/core'

export interface Category {
  id: string
  name: string
  color: string
}

export interface Draft {
  id: string
  body: string
  document?: JSONContent
  categoryId: string | null
  photoIds: string[]
}

export interface Memo extends Draft {
  createdAt: number
}

export interface Photo {
  id: string
  original: Blob
  thumbnail: Blob
}

export const newDraftId = 'new'
// User category ids are generated as hex strings. This id never enters the editable store.
export const archiveId = 'archive'

let database: Promise<IDBDatabase> | undefined

function openDatabase() {
  return database ??= new Promise<IDBDatabase>((resolve, reject) => {
    const opening = indexedDB.open('shijian-memo', 1)
    opening.onupgradeneeded = () => {
      for (const name of ['memos', 'categories', 'drafts', 'photos']) {
        opening.result.createObjectStore(name, { keyPath: 'id' })
      }
    }
    opening.onsuccess = () => {
      const db = opening.result
      db.onversionchange = () => {
        db.close()
        database = undefined
      }
      resolve(db)
    }
    opening.onerror = () => {
      database = undefined
      reject(opening.error)
    }
  })
}

function result<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

async function transaction<T>(
  stores: string[],
  mode: IDBTransactionMode,
  run: (tx: IDBTransaction) => Promise<T> | T,
): Promise<T> {
  const db = await openDatabase()
  const tx = db.transaction(stores, mode)
  const complete = new Promise<void>((resolve, reject) => {
    tx.oncomplete = () => resolve()
    tx.onabort = () => reject(tx.error ?? new Error('本机写入已取消'))
  })
  try {
    const [value] = await Promise.all([run(tx), complete])
    return value
  } catch (error) {
    try { tx.abort() } catch { /* The transaction has already ended. */ }
    await complete.catch(() => undefined)
    throw error
  }
}

export function readTimeline() {
  return transaction(['memos', 'categories', 'drafts'], 'readonly', async tx => {
    const [memos, categories, drafts] = await Promise.all([
      result<Memo[]>(tx.objectStore('memos').getAll()),
      result<Category[]>(tx.objectStore('categories').getAll()),
      result<Draft[]>(tx.objectStore('drafts').getAll()),
    ])
    return { memos, categories, drafts }
  })
}

export function readPhoto(id: string) {
  return transaction(['photos'], 'readonly', tx =>
    result<Photo | undefined>(tx.objectStore('photos').get(id)),
  )
}

export function makeId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
}

function removeOrphans(store: IDBObjectStore, previous: string[], retained: string[]) {
  for (const id of new Set(previous)) {
    if (!retained.includes(id)) store.delete(id)
  }
}

function preparePhotoChange(tx: IDBTransaction, id: string) {
  return Promise.all([
    result<Memo | undefined>(tx.objectStore('memos').get(id)),
    result<Draft | undefined>(tx.objectStore('drafts').get(id)),
  ])
}

export function writeDraft(draft: Draft, additions: Photo[]) {
  return transaction(['memos', 'drafts', 'photos'], 'readwrite', async tx => {
    const [memo, previous] = await preparePhotoChange(tx, draft.id)
    const photos = tx.objectStore('photos')
    for (const photo of additions) photos.put(photo)
    tx.objectStore('drafts').put(draft)
    removeOrphans(photos, previous?.photoIds ?? [], [...draft.photoIds, ...(memo?.photoIds ?? [])])
  })
}

export function commitMemo(draft: Draft, memoId: string) {
  return transaction(['memos', 'categories', 'drafts', 'photos'], 'readwrite', async tx => {
    const [previous, written] = await preparePhotoChange(tx, draft.id)
    const categoryExists = draft.categoryId === archiveId ||
      (draft.categoryId && await result(tx.objectStore('categories').get(draft.categoryId)))
    const memo: Memo = {
      ...draft,
      id: memoId,
      categoryId: categoryExists ? draft.categoryId : null,
      createdAt: previous?.createdAt ?? Date.now(),
    }
    tx.objectStore('memos').put(memo)
    tx.objectStore('drafts').delete(draft.id)
    removeOrphans(
      tx.objectStore('photos'),
      [...(previous?.photoIds ?? []), ...(written?.photoIds ?? [])],
      memo.photoIds,
    )
    return memo
  })
}

/** Change only the filing information, never publish the editing draft. */
export function moveMemo(id: string, from: string | null, to: string | null) {
  return transaction(['memos', 'categories', 'drafts'], 'readwrite', async tx => {
    const [memo, draft] = await preparePhotoChange(tx, id)
    if (!memo || memo.categoryId !== from) throw new Error('备忘已更改')
    if (to && to !== archiveId && !await result(tx.objectStore('categories').get(to))) {
      throw new Error('分类已更改')
    }
    memo.categoryId = to
    tx.objectStore('memos').put(memo)
    if (draft && draft.categoryId === from) {
      draft.categoryId = to
      tx.objectStore('drafts').put(draft)
    }
    return { memo, draft }
  })
}

export function discardDraft(id: string) {
  return transaction(['memos', 'drafts', 'photos'], 'readwrite', async tx => {
    const [memo, draft] = await preparePhotoChange(tx, id)
    tx.objectStore('drafts').delete(id)
    removeOrphans(tx.objectStore('photos'), draft?.photoIds ?? [], memo?.photoIds ?? [])
  })
}

export function deleteMemo(id: string) {
  return transaction(['memos', 'drafts', 'photos'], 'readwrite', async tx => {
    const [memo, draft] = await preparePhotoChange(tx, id)
    tx.objectStore('memos').delete(id)
    tx.objectStore('drafts').delete(id)
    removeOrphans(tx.objectStore('photos'), [...(memo?.photoIds ?? []), ...(draft?.photoIds ?? [])], [])
  })
}

export const normalizedName = (name: string) => name.trim().normalize('NFKC').toLowerCase()

export function writeCategory(category: Category) {
  return transaction(['categories'], 'readwrite', async tx => {
    const store = tx.objectStore('categories')
    const categories = await result<Category[]>(store.getAll())
    const exists = categories.some(other =>
      other.id !== category.id && normalizedName(other.name) === normalizedName(category.name),
    )
    if (exists) throw new Error('已存在同名分类。')
    store.put(category)
  })
}

export function deleteCategory(id: string) {
  return transaction(['categories', 'memos', 'drafts'], 'readwrite', async tx => {
    const memos = tx.objectStore('memos')
    const drafts = tx.objectStore('drafts')
    const [saved, unsaved] = await Promise.all([
      result<Memo[]>(memos.getAll()),
      result<Draft[]>(drafts.getAll()),
    ])
    tx.objectStore('categories').delete(id)
    for (const memo of saved) {
      if (memo.categoryId === id) memos.put({ ...memo, categoryId: null })
    }
    for (const draft of unsaved) {
      if (draft.categoryId === id) drafts.put({ ...draft, categoryId: null })
    }
  })
}
