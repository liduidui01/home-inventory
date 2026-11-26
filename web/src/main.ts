// Older Android WebViews lack this global used by the bundled Vue runtime.
if (typeof globalThis === 'undefined') {
  Object.defineProperty(window, 'globalThis', { value: window, configurable: true })
}

import('./mount')
