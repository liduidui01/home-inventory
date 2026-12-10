interface ThemeWindow extends Window {
 householdSystemDark?: boolean
 householdReduceMotion?: boolean
}

const host = window as ThemeWindow
const system = window.matchMedia('(prefers-color-scheme: dark)')

export function installSystemTheme(themeColors = { light: '#f6f7f8', dark: '#151a22' }){
 const root = document.documentElement
 const update = ()=>{
  const dark = host.householdSystemDark ?? system.matches
  root.dataset.systemTheme = dark?'dark':'light'
  if(host.householdReduceMotion)root.dataset.reducedMotion='true'
  else delete root.dataset.reducedMotion
  document.querySelector<HTMLMetaElement>('meta[name="theme-color"]')?.setAttribute('content',dark?themeColors.dark:themeColors.light)
 }
 update()
 system.addListener(update)
 window.addEventListener('household-theme',update)
}
