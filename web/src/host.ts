import { Capacitor, registerPlugin } from '@capacitor/core'

interface MemoHost {
  consumeShortcut(): Promise<{ compose: boolean }>
  showKeyboard(): Promise<void>
}

export const isAndroid = Capacitor.getPlatform() === 'android'
export const memoHost = registerPlugin<MemoHost>('Shijian')
