import './android-compat.css'

// Android 8's SDK image ships Chromium 69. These APIs arrived later.
if(typeof globalThis==='undefined')Object.defineProperty(window,'globalThis',{value:window,configurable:true})
if(!Object.fromEntries)Object.defineProperty(Object,'fromEntries',{value:(entries:Iterable<[PropertyKey,unknown]>)=>{
 const result:Record<PropertyKey,unknown>={}
 for(const [key,value] of entries)Object.defineProperty(result,key,{value,writable:true,enumerable:true,configurable:true})
 return result
},writable:true,configurable:true})
if(!String.prototype.replaceAll)Object.defineProperty(String.prototype,'replaceAll',{value:function(this:string,search:string|RegExp,replacement:string){
 if(search instanceof RegExp){if(!search.global)throw new TypeError('replaceAll requires a global regular expression');return this.replace(search,replacement)}
 return this.replace(new RegExp(String(search).replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'g'),replacement)
},writable:true,configurable:true})
if(!Blob.prototype.text)Object.defineProperty(Blob.prototype,'text',{value:function(this:Blob){return new Promise<string>((resolve,reject)=>{
 const reader=new FileReader();reader.onload=()=>resolve(String(reader.result??''));reader.onerror=()=>reject(reader.error||new Error('读取文件失败'));reader.onabort=()=>reject(new Error('已取消读取文件'));reader.readAsText(this)
})},writable:true,configurable:true})
if(!Blob.prototype.arrayBuffer)Object.defineProperty(Blob.prototype,'arrayBuffer',{value:function(this:Blob){return new Promise<ArrayBuffer>((resolve,reject)=>{
 const reader=new FileReader();reader.onload=()=>resolve(reader.result as ArrayBuffer);reader.onerror=()=>reject(reader.error||new Error('读取文件失败'));reader.onabort=()=>reject(new Error('已取消读取文件'));reader.readAsArrayBuffer(this)
})},writable:true,configurable:true})
const gap=document.createElement('div')
gap.style.cssText='display:flex;flex-direction:column;row-gap:1px;position:absolute;visibility:hidden'
gap.appendChild(document.createElement('div'));gap.appendChild(document.createElement('div'))
document.documentElement.appendChild(gap)
if(gap.scrollHeight!==1)document.documentElement.classList.add('android-no-flex-gap')
gap.remove()
