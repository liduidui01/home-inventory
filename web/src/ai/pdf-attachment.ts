import {AnnotationMode,GlobalWorkerOptions,getDocument} from 'pdfjs-dist'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

export async function readDesktopPdf(file:File):Promise<{text:string;images:string[]}> {
 // Load the bundled parser on demand. PDF.js uses its local loopback worker
 // when this module registers its message handler in the current document.
 await import(/* @vite-ignore */ worker)
 GlobalWorkerOptions.workerSrc=worker
 const task=getDocument({data:new Uint8Array(await file.arrayBuffer()),useWasm:false})
 try{
  const document=await task.promise
  if(document.numPages<1||document.numPages>6)throw new Error('一次最多读取 6 页 PDF，请把所需页面单独保存。')
  const text:string[]=[],images:string[]=[]
  for(let n=1;n<=document.numPages;n++){
   const page=await document.getPage(n)
   const content=await page.getTextContent()
   const plain=content.items.map(item=>'str' in item?item.str+(item.hasEOL?'\n':' '):'').join('').trim()
   if(plain){text.push('第 '+n+' 页\n'+plain);continue}
   const {width,height}=page.getViewport({scale:1})
   const viewport=page.getViewport({scale:1400/Math.max(width,height)})
   const canvas=window.document.createElement('canvas')
   canvas.width=Math.max(1,Math.ceil(viewport.width));canvas.height=Math.max(1,Math.ceil(viewport.height))
   await page.render({canvas,viewport,annotationMode:AnnotationMode.DISABLE}).promise
   images.push(canvas.toDataURL('image/jpeg',.82))
  }
  return {text:text.join('\n\n'),images}
 }finally{await task.destroy()}
}
