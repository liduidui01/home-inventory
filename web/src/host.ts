import { Capacitor, registerPlugin } from '@capacitor/core'

interface MemoHost {
  consumeShortcut(): Promise<{ compose: boolean }>
  systemPreferences(): Promise<{ dark: boolean; reduceMotion: boolean }>
  showKeyboard(): Promise<void>
  openWebLink(options: { url: string }): Promise<void>
}

export const isAndroid = Capacitor.getPlatform() === 'android'
export const memoHost = registerPlugin<MemoHost>('Shijian')
