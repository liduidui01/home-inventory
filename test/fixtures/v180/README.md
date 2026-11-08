# v1.8.0 合成验收样例

`acceptance.json` 是测试信封，**不是可直接导入的家庭文件或完整备份**。数据全部为人工合成，不包含个人库存、真实凭据或照片。

- `seed.document` 是现有 household-import v1 输入；`seed.series` 按 `prefix`＋两位编号生成物品key、按 `name_prefix`＋两位编号生成名称，合并到document.items。数量／日期取template，不按执行当天改写。
- `seed.archive_keys` 在种子登记后通过已有归档操作处理。key仅为测试映射，实际数据库ID由真实回执返回，不假定固定编号。
- 一共71条物品，其中70条当前物品、1条归档；65条当前食品超过50条摘要上限及60条页面限制；两条同名电子配件、零库存、小数数量、多个单位、空日期和长名称用于边界验收。
- `reference_date` 固定为2026-11-06，仅供测试。未来查询实现通过测试时钟注入，生产按设备本地日期；不能为通过测试而修改系统时钟。
- query_cases的expected使用测试key。`include_series`指该系列所有key，`series_slice`为从1开始、含首尾编号的范围；id_asc/id_desc仅用于无购买日期的稳定编号断言。
- planned_cases是后续阶段的验收要求，本阶段尚不执行模型推断、流式、权限新增逻辑或新的查询／修改接口。

运行 `python3 test/v180_prepare.py`：在自有临时目录中调用现有PHP AI登记事务，核对种子可写、档案、数量／日期、已有备份往返及查询预期的数据基础。SQL只用来检查已声明样例，**不是新增查询功能的实现**。

第5阶段已将query_cases接入真实 `/ai/query`。`query-golden.json`是实际PHP查询生成的8组结果，安卓用同一合成家庭与固定日期逐字段对照；动态generation／接收端revision先规范化，其他结果均按实际字段核对。生产语义词表为`server/ai-query-rules.json`，不在两个平台各维护一份。

`python3 test/v180_ai_query.py`验证PHP真实查询；`test/v180_ai_query_frontend.py`验证共用意图与出站摘要；`test/v180_ai_query_state.py`验证统一聊天控制；安卓`HouseholdAiQueryTest`验证实际SQLite与黄金结果。

第6阶段新增`operations-golden.json`，由`test/v180_ai_operations_golden.py`执行真实PHP预览／提交／重放／撤销，核对6组操作及恢复后的实际业务值；第7阶段`HouseholdAiMutationsParityTest`已在API26／36分别逐字段核对，保留实际document_hash，规范动态审计值／代次／revision／预览hash。PHP与安卓的事务故障、权限及并发另有专项，不用黄金样例替代，见[第6阶段](../../../docs/V1.8.0-STAGE6.md)及[第7阶段](../../../docs/V1.8.0-STAGE7.md)。
