// In-memory navigation state only; no inventory or personal data is persisted.
export interface InventoryView {query:string;location:string;category:string;tag:string;brand:string;itemState:string;filter:string;page:number;emptyFields:string[]}
const views=new Map<string,InventoryView>()
export function rememberInventoryView(path:string,view:InventoryView){
 views.delete(path);views.set(path,view)
 if(views.size>12)views.delete(views.keys().next().value!)
}
export const recalledInventoryView=(path:string)=>views.get(path)
export const forgetInventoryView=(path:string)=>views.delete(path)
