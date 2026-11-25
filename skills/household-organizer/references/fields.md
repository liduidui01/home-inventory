# 家庭整理文件字段

顶层：`{"format":"household-import","version":1,"metadata":[],"items":[],"reminders":[],"lists":[]}`。四个数组可以省略，至少有一条记录。每个日期使用 `YYYY-MM-DD`，时刻使用 `HH:mm`；数字使用JSON数值，不带单位、货币符号或“约”。

## 收纳资料 metadata

`kind`：`location`（位置）、`category`（分类）、`state`（状态）、`tag`（标签）、`brand`（品牌）；`value` 为名称。

分类选填 `fields`：`expiry/purchase/shelf_life/price/season/daily_cost/brand/tags/state/note`，分别是到期、购买时间、保质期、购买总价、季节、日均成本、品牌、标签、状态、备注。日均成本由应用计算，不能直接导入一个计算结果。

分类选填 `custom_fields`：`[{"key":"size","label":"尺码","type":"text"}]`。`key` 稳定且唯一，`type` 为 `text/number/date`。已有同名资料保留其原配置，不会覆盖。

## 物品 items

| 字段 | 含义及值 |
| --- | --- |
| name | 必填：非空名称 |
| quantity | 必填：实际数量，有限数值且大于等于0 |
| key | 文件内关联标识，如 kitchen-milk；可省略，不是数据库ID |
| location / category | 位置、分类；新分类应在metadata声明 |
| unit | 自定义单位，如盒、件、克、千克、毫升、米；默认件 |
| min_quantity | 库存下限，大于等于0；未设置不提醒 |
| due_date | 到期日期；未知留空，不猜测 |
| reminder_days | 提前提醒天数，非负整数；省略使用应用默认 |
| reminder_time | 每天提醒时刻；默认09:00 |
| purchased_date | 购买日期，未提供时默认当前当地日期（应用内为local_date），明确日期优先 |
| shelf_life_days | 包装标明的保质期天数，非负整数；不擅自按购买日推算有效期 |
| price | 本条物品购买总价，大于等于0，不是单价 |
| season / state / brand | 使用季节、状态、品牌，文字 |
| tags | 标签文字数组，如["备用","旅行"] |
| custom_values | 自定义字段对象，如{"size":"M"}；对应分类custom_fields.key |
| note | 备注；可写用户明确说出的不确定情况 |

归档状态、提醒计算结果、操作者和操作历史不在此格式中创建；图片在应用里单独上传。

## 家庭事项 reminders

`name` 必填。`due_date` 可留空。选填 `reminder_days`（非负整数，默认 0）、`reminder_time`（默认留空，设置时需要日期）、`period_unit`（`none/day/week/month/year`，默认none）、`period_interval`（正整数，默认1）、`note`。设置重复也需要明确日期。例如每3个月换滤芯使用 `period_unit:"month",period_interval:3`。

## 清单 lists

`name` 必填，`note` 可省略。`kind` 为 `outing`（出门清单，默认）或 `outfit`（衣物穿搭）；出门清单的 `scene` 为 `travel/work/sport/custom`，默认custom，穿搭scene为空。

`entries` 为项目数组，项目必填 `title`，选填 `quantity`（大于0，默认1）、`item_key`（关联本文件某件物品的key）。出门项目支持 `checked`（默认false），新文件通常直接写文字待办，无需关联物品。

穿搭项目填写 `slot`：上身upper、下身lower、鞋子shoes、配饰accessory，可以同部位多件；checked为false。衣物本身的tags建议包含对应中文部位，便于应用筛选；slot是组合中的部位，二者不替代。图片沿用物品主图，搭配不扣库存。不能用数据库ID关联已有家庭物品。

## 缺失与错误

必要字段缺失会阻止本次提交。选填字段留空允许导入；无效选填内容由应用警告并忽略。应用仍会校验文件结构和容量。导入前必须让用户核对预览，不把“能导入”当作内容准确的证明。
