import { shallowRef } from 'vue'

export interface ConfirmationOptions {title:string;message:string;confirmText?:string;danger?:boolean}
interface Confirmation extends ConfirmationOptions {resolve:(value:boolean)=>void}
export const confirmation=shallowRef<Confirmation>()

/** The native dialog makes the background inert; reject duplicate requests. */
export function confirmAction(options:ConfirmationOptions):Promise<boolean>{
 if(confirmation.value)return Promise.resolve(false)
 return new Promise(resolve=>{confirmation.value={...options,resolve}})
}
export function finishConfirmation(value:boolean){const current=confirmation.value;confirmation.value=undefined;current?.resolve(value)}
