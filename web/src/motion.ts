/** Retiring surfaces keep their pixels briefly while releasing interaction immediately. */
export function retireSurface(element: Element) {
  element.setAttribute('aria-hidden', 'true')
  element.setAttribute('inert', '')
  for (const control of element.querySelectorAll<HTMLElement>('button, input, textarea, [tabindex], a[href]')) {
    control.tabIndex = -1
  }
}

let observer: IntersectionObserver | undefined
const observed = new Map<Element, () => void>()

export function whenNearViewport(element: Element, load: () => void) {
  if (!('IntersectionObserver' in window)) {
    load()
    return () => {}
  }
  observer ??= new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue
      const ready = observed.get(entry.target)
      observer?.unobserve(entry.target)
      observed.delete(entry.target)
      ready?.()
    }
  }, { rootMargin: '160px' })
  observed.set(element, load)
  observer.observe(element)
  return () => {
    observer?.unobserve(element)
    observed.delete(element)
  }
}

export interface SurfaceFrame {
  transform: string
  opacity: string
}

export function readSurfaceFrame(element: Element): SurfaceFrame {
  const frame = getComputedStyle(element)
  return { transform: frame.transform, opacity: frame.opacity }
}

export function setSurfaceFrame(element: HTMLElement, kind: 'retire' | 'resume', frame: SurfaceFrame) {
  element.style.setProperty('--' + kind + '-transform', frame.transform)
  element.style.setProperty('--' + kind + '-opacity', frame.opacity)
}
