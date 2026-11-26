import type { CapacitorConfig } from '@capacitor/cli'

const config: CapacitorConfig = {
  appId: 'app.shijian.memo',
  appName: '时笺',
  webDir: '../.release/android-web',
  server: { androidScheme: 'https' },
  plugins: { CapacitorHttp: { enabled: false } },
}

export default config
