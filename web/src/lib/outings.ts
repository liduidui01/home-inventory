import type {OutingScene,OutfitSlot} from '../types'
export const scenes:Record<OutingScene,{label:string;items:string[]}>={
 travel:{label:'旅游',items:['证件','手机','充电器','换洗衣物','洗漱用品']},
 work:{label:'上班',items:['手机','钥匙','门禁卡','电脑','充电器']},
 sport:{label:'运动',items:['运动服','运动鞋','水杯','毛巾']},
 custom:{label:'自定义',items:[]},
}
export const slots:Record<OutfitSlot,string>={upper:'上身',lower:'下身',shoes:'鞋子',accessory:'配饰'}
