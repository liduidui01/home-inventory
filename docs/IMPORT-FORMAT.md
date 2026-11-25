# 家庭整理文件 v1

电脑和安卓接收同一种 UTF-8 JSON 文件。此格式是新增数据，不是完整备份；不包含管理员、设备凭据、历史记录或图片。

```json
{"format":"household-import","version":1,"metadata":[{"kind":"location","value":"厨房"}],"items":[{"key":"milk","name":"牛奶","quantity":2,"unit":"盒","location":"厨房","category":"食品","due_date":"2026-12-01","reminder_days":7,"reminder_time":"09:00","min_quantity":1}],"reminders":[],"lists":[{"name":"购物清单","entries":[{"item_key":"milk","title":"牛奶","quantity":1}]}]}
```

顶层 `metadata`、`items`、`reminders`、`lists` 可省略，存在时须是数组；至少有一条可导入记录。`format` 固定 `household-import`，`version` 为整数 1。最多 20,000 条业务记录，文件最多 5 MiB。

- `metadata`：`kind` 为 `location/category/state/tag/brand`，`value` 为名称；分类可含 `fields` 和 `custom_fields`，形状与设置相同。已有同名资料保留原配置。自定义字段应给稳定 `key`；省略时按字段顺序生成。
- `items`：必需 `name`（非空文字）与 `quantity`（大于等于 0 的有限数值）。选填 `key/location/category/state/brand/unit/min_quantity/reminder_days/reminder_time/due_date/purchased_date/shelf_life_days/price/season/tags/custom_values/note`。`key` 是本文件内唯一关联标识；无效或重复时忽略并警告。无图像字段。
- `reminders`：必需 `name`；选填 `due_date/reminder_days/reminder_time/period_unit/period_interval/note`。周期为 `none/day/week/month/year`。
- `lists`：必需 `name`，选填 `note/entries`。项目必需 `title`，选填 `quantity`（默认 1，须大于 0）、`item_key`（关联本文件物品；无法关联时作为普通文字项目）、`checked`（默认 false）。

日期是 `YYYY-MM-DD`，时刻是 `HH:mm`。物品提醒时刻默认 `09:00`，提前天数默认应用设置，单位默认“件”。待办只需名称，日期及提醒时刻未填时保留为空，待办提前天数默认 0。只有提供日期后才可设置提醒时刻或重复。空白或缺失选填信息不阻止导入；选填错误显示警告并按默认值/空值处理。未在现有分类或本文件 metadata 声明的分类转为“未分类”。不猜测数量、购买时间或有效期。

## 接口

`POST /api/v1/household-import/preview`，正文 `{"document":{...}}`：返回 `records`（归一化的四类数组）、`summary`（metadata/items/reminders/lists/list_entries/total_quantity）、`errors`、`warnings`、`hash`、`source_hash`、`duplicate`、`can_commit`。问题为 `{section,row,field,message}`；行号从 1 开始。结构不正确时返回 422。

`POST /api/v1/household-import/commit`，正文 `{"document":{...},"hash":"预览返回的hash"}`：在事务中重新归一化并比对预览哈希，然后全部新增。返回 `count`（物品数）、`summary`、`skipped`、`duplicate`；相同文档内容已经导入时不重复新增，返回 `skipped:true,duplicate:true`。source_hash 根据递归键排序的输入文档 canonical JSON 生成（无空白，Unicode和斜杠不转义，custom_values 空对象为 {}）；hash 绑定 document 与归一化 records 的 canonical JSON，资料变化导致归一化结果变化时要求重新预览。

## v1.5.0 其他接口约定

- `POST /items/batch`：`{operation:"archive"|"delete",ids:[整数编号],expected_revision?:"..."}`。去重后的全部编号必须存在且状态适用，否则整批回滚；永久删除只限已归档物品。
- `POST /items/clear-archive`：`{expected_ids:[确认时的全部归档编号]}`；实际集合变化时拒绝，防止误清新增归档。
- `GET /items/{id}/photo`：`{mime:"image/jpeg",data:"base64",hash:"sha256"}`，无图 404；PUT 同形状（无需 hash），DELETE 移除。JPEG 最长边 960，最多 98,304 字节，拒绝 EXIF 和非 JPEG；状态仅提供 `photo_hash`。
- `PUT /settings`：原有 `family_name/reminder_days` 加可选 `units:string[]`，未提交 units 时保留已有值。单位去重、非空，每项最多 50 字符，最多 100 项。
- 物品和事项新增 `reminder_time`，未填或空白为 `09:00`。
- 完整备份为 `household-backup` v3，原表加 `item_photos(item_id,mime,data,hash)`（data 为 base64）及 `import_batches(hash,imported_at)`。继续读取 v1/v2；旧备份缺失时刻填 09:00，图片和导入批次清空。schema 3。
