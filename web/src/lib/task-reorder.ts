import {nextTick,onBeforeUnmount,onMounted,ref,shallowRef} from 'vue'

type Move={id:number;anchor:number;group:string;position:'before'|'after'}
type Target={key:string;id:number;group?:string;menu:()=>void}
type Slot={id:number;center:number}
type Drag={row:HTMLElement;preview:HTMLElement;slots:Slot[];initial:number;index:number;height:number;grabX:number;grabY:number;x:number;y:number;moved:boolean}
type Press={target:Target;row:HTMLElement;pointer:number;x:number;y:number;timer:number;held:boolean;drag?:Drag}

export function useTaskReorder(commit:(move:Move)=>Promise<void>,isBusy:()=>boolean){
 const order=shallowRef(new Map<string,number[]>())
 const placeholder=ref<HTMLElement>(),dragging=ref(false),saving=ref(false)
 const moves:Move[]=[]
 let press:Press|undefined,frame=0
 let landing:{preview:HTMLElement;row:HTMLElement;timer:number}|undefined
 let suppressed:{key:string;until:number}|undefined

 function showOrder(group:string,ids?:number[]){
  const next=new Map(order.value)
  if(ids)next.set(group,ids);else next.delete(group)
  order.value=next
 }

 // Relayout only the matching group, preserving other rows and newly loaded entries.
 function project<T>(rows:T[],getId:(row:T)=>number,getGroup:(row:T)=>string|undefined):T[]{
  if(!order.value.size)return rows
  const positions=new Map<string,Map<number,number>>()
  for(const [group,ids] of order.value)positions.set(group,new Map(ids.map((id,index)=>[id,index])))
  const sorted=new Map<string,T[]>()
  for(const row of rows){
   const group=getGroup(row)
   if(group===undefined||!positions.get(group)?.has(getId(row)))continue
   const peers=sorted.get(group)??[]
   peers.push(row);sorted.set(group,peers)
  }
  for(const [group,peers] of sorted){
   const rank=positions.get(group)!
   peers.sort((a,b)=>rank.get(getId(b))!-rank.get(getId(a))!)
  }
  return rows.map(row=>{
   const group=getGroup(row)
   return group!==undefined&&positions.get(group)?.has(getId(row))?sorted.get(group)!.pop()!:row
  })
 }

 function finishLanding(){
  if(!landing)return
  window.clearTimeout(landing.timer);landing.preview.remove()
  if(placeholder.value===landing.row)placeholder.value=undefined
  landing=undefined
 }
 function place(drag:Drag,x:number,y:number){drag.preview.style.transform=`translate3d(${x}px,${y}px,0)`}

 function lift(current:Press,group:string){
  const {row}=current, list=row.parentElement
  if(!list)return
  const rows=Array.from(list.querySelectorAll<HTMLElement>('[data-sort-id]')).filter(node=>node.dataset.sortGroup===group)
  const initial=rows.indexOf(row)
  if(initial<0||rows.length<2)return
  const bounds=row.getBoundingClientRect(),base=list.getBoundingClientRect().top+window.scrollY+list.clientTop
  const slots=rows.flatMap((node,index)=>node===row?[]:[{
   id:Number(node.dataset.sortId),center:base+node.offsetTop+node.offsetHeight/2-(index>initial?row.offsetHeight:0),
  }])
  const preview=row.cloneNode(true) as HTMLElement
  preview.removeAttribute('data-sort-id');preview.removeAttribute('id');preview.classList.remove('task-reorder-move')
  preview.classList.add('task-reorder-preview');preview.setAttribute('aria-hidden','true');preview.setAttribute('inert','')
  preview.querySelectorAll<HTMLElement>('a,button,[tabindex]').forEach(node=>{node.tabIndex=-1})
  preview.style.width=`${bounds.width}px`
  const drag:Drag={row,preview,slots,initial,index:initial,height:row.offsetHeight,grabX:current.x-bounds.left,grabY:current.y-bounds.top,x:current.x,y:current.y,moved:false}
  place(drag,bounds.left,bounds.top);document.body.appendChild(preview)
  current.drag=drag;placeholder.value=row;dragging.value=true
 }

 function requestScroll(){if(!frame)frame=requestAnimationFrame(scroll)}
 function scroll(){
  frame=0
  const drag=press?.drag
  if(!drag?.moved)return
  const height=window.visualViewport?.height??window.innerHeight
  const speed=drag.y<80?-Math.min(18,(80-drag.y)*.24):drag.y>height-100?Math.min(18,(drag.y-height+100)*.24):0
  if(!speed)return
  const previous=window.scrollY
  window.scrollBy(0,Math.sign(speed)*Math.ceil(Math.abs(speed)))
  if(window.scrollY!==previous){moveSlot(drag);requestScroll()}
 }
 function moveSlot(drag:Drag){
  if(!press||press.target.group===undefined)return
  const center=drag.y-drag.grabY+drag.height/2+window.scrollY
  let index=drag.index
  // Slot midpoints use the cached layout with the moving row removed. Inserting
  // its height on one side makes reversing direction stable around a boundary.
  while(index>0&&center<drag.slots[index-1]!.center)index--
  while(index<drag.slots.length&&center>drag.slots[index]!.center+drag.height)index++
  if(index===drag.index)return
  drag.index=index
  const ids=drag.slots.map(slot=>slot.id)
  ids.splice(index,0,press.target.id)
  showOrder(press.target.group,ids)
 }

 function start(event:PointerEvent,target:Target){
  if(event.button!==0||!event.isPrimary)return
  suppressed=undefined
  if(isBusy()&&!saving.value)return
  if(event.target instanceof Element&&event.target.closest('button:not([data-reorder-menu])'))return
  if(press)return
  finishLanding()
  const current:Press={target,row:event.currentTarget as HTMLElement,pointer:event.pointerId,x:event.clientX,y:event.clientY,held:false,timer:0}
  press=current
  current.timer=window.setTimeout(()=>{
   if(press!==current||!current.row.isConnected)return
   current.held=true
   if(target.group!==undefined)lift(current,target.group)
  },380)
 }
 function move(event:PointerEvent){
  const current=press
  if(!current||event.pointerId!==current.pointer)return
  const distance=Math.hypot(event.clientX-current.x,event.clientY-current.y)
  if(!current.held||!current.drag){if(distance>=10)cancel();return}
  const {drag}=current
  drag.moved=drag.moved||distance>=4
  drag.x=event.clientX;drag.y=event.clientY
  place(drag,drag.x-drag.grabX,drag.y-drag.grabY)
  if(drag.moved){moveSlot(drag);requestScroll()}
 }

 function restoreProjection(current:Press){
  const {drag,target}=current
  if(!drag||target.group===undefined||drag.index===drag.initial)return
  const ids=drag.slots.map(slot=>slot.id)
  ids.splice(drag.initial,0,target.id)
  showOrder(target.group,ids)
 }
 function resetPress(){
  if(press)window.clearTimeout(press.timer)
  press=undefined;dragging.value=false
  if(frame)cancelAnimationFrame(frame)
  frame=0
 }
 function cancel(){
  if(press){
   const current=press
   restoreProjection(current)
   current.drag?.preview.remove()
   if(current.drag)placeholder.value=undefined
  }
  resetPress();finishLanding()
  if(!saving.value)order.value=new Map()
 }
 function settle(drag:Drag){
  const pending={preview:drag.preview,row:drag.row,timer:0}
  landing=pending
  void nextTick(()=>{
   if(landing!==pending)return
   const list=drag.row.parentElement
   if(!list||!drag.row.isConnected||document.documentElement.dataset.reducedMotion==='true'||window.matchMedia('(prefers-reduced-motion: reduce)').matches){finishLanding();return}
   const listBounds=list.getBoundingClientRect()
   drag.preview.classList.add('task-reorder-landing')
   place(drag,listBounds.left+list.clientLeft+drag.row.offsetLeft,listBounds.top+list.clientTop+drag.row.offsetTop)
   pending.timer=window.setTimeout(finishLanding,205)
  })
 }
 async function saveMoves(){
  if(saving.value)return
  saving.value=true
  try{
   while(moves.length)await commit(moves.shift()!)
  }catch{
   moves.length=0;cancel() // Shared receipts report any uncertain or failed write.
  }finally{
   saving.value=false
   if(!press?.drag)order.value=new Map()
  }
 }
 function release(event:PointerEvent){
  const current=press
  if(!current||event.pointerId!==current.pointer)return
  if(current.held)move(event)
  if(press!==current)return
  const {drag,held,target}=current
  resetPress()
  if(!held)return
  suppressed={key:target.key,until:performance.now()+600}
  if(drag)settle(drag)
  if(!drag?.moved){if(!saving.value)order.value=new Map();target.menu();return}
  if(drag.initial===drag.index||target.group===undefined){if(!saving.value)order.value=new Map();return}
  const after=drag.index===drag.slots.length
  const anchor=drag.slots[after?drag.index-1:drag.index]!.id
  moves.push({id:target.id,anchor,group:target.group,position:after?'after':'before'})
  void saveMoves()
 }
 function context(event:MouseEvent,target:Target){
  if(press||event.button===2||('pointerType' in event&&event.pointerType==='touch')){
   event.preventDefault()
   if(!press&&event.button===2&&(!('pointerType' in event)||event.pointerType!=='touch'))target.menu()
  }
 }
 function suppressClick(event:MouseEvent,key:string){
  if(suppressed?.key!==key||event.detail===0||performance.now()>suppressed.until)return
  suppressed=undefined;event.preventDefault();event.stopPropagation()
 }
 function preventScroll(event:TouchEvent){if(dragging.value&&event.cancelable)event.preventDefault()}
 function cancelPointer(event:PointerEvent){if(press?.pointer===event.pointerId)cancel()}
 onMounted(()=>{
  window.addEventListener('pointermove',move)
  window.addEventListener('pointerup',release)
  window.addEventListener('pointercancel',cancelPointer)
  window.addEventListener('blur',cancel)
 })
 onBeforeUnmount(()=>{
  cancel()
  window.removeEventListener('pointermove',move)
  window.removeEventListener('pointerup',release)
  window.removeEventListener('pointercancel',cancelPointer)
  window.removeEventListener('blur',cancel)
 })
 return {placeholder,dragging,saving,project,start,context,suppressClick,preventScroll,cancel}
}
