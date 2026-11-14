// A single, temporary return context for the reminder -> item editor flow.
// Destinations are captured locally from /reminders; no URL-supplied return path is used.
export interface ReminderView {path:string;query:string;completed:boolean;duePage:number;lowPage:number;reminderPage:number;scrollX:number;scrollY:number}
let pending:{itemId:string;view:ReminderView}|undefined
export function rememberReminderView(itemId:string,view:ReminderView){pending={itemId,view}}
export function reminderReturnPath(itemId:unknown,source:unknown){return source==='reminders'&&typeof itemId==='string'&&pending?.itemId===itemId?pending.view.path:undefined}
export function takeReminderView(path:string){if(pending?.view.path!==path)return;const view=pending.view;pending=undefined;return view}
export function forgetReminderView(){pending=undefined}
