# 当前开发上下文

更新 2026-11-18。新对话先读项目 AGENTS、[开发准则](DEVELOPMENT-PRINCIPLES.md)和本文。按[历史索引](DEVELOPMENT-HISTORY.md)核对用户决策、实际 Git 标签和产物。

## 当前用户意图

- AI 为日常主入口。同一个助手能记库存、找物品、管理位置分类、准备待办及清单，开发阶段允许它合理分类、补齐已约定的默认值并提出整理办法。纸巾和普通暖宝宝优先复用日用品分类，缺少合适分类时创建。购买日未知时用当天，数量和有效期未知时由用户补充。
- 两端启动先进入助手，键盘 Ctrl／⌘ + K 直达聊天，搜索留在物品页。视觉方向为清新、圆润的浅色界面。正常写入、回执和撤销由真实业务接口完成。永久删除、整库恢复和设备权限操作由助手准备入口，用户在对应页面确认。
- HX 和 Cherry 只需在本机填写各自的密钥。HX 新连接目录返回 `gpt-6.1-sol` 时优先使用。用户已有明确选择时保留。OpenAI、DeepSeek 与自定义中转保留。模型和推理强度从聊天内应用。已保存配置匹配原地址、协议和鉴权时保留凭据。
- 手机之间在同一局域网扫码后双向传输，保留原 Windows 与安卓联动。接收端核对后整份覆盖，回退只恢复上一次覆盖前。家庭邀请停用，保留已加入成员、绑定与历史。昵称改同一成员编号，已有记录相应显示新昵称。
- 每版提交代码、测试及文档，建附注标签并归档该标签的源码。安装包、源码和说明集中在 dist/v版本。独立技能 ZIP 按需生成。用户数据、个人备忘、原签名、凭据及历史交付包均留原处。仓库不自动推送远程。

## 当前版本 v1.12.0

Android versionCode 14。v1.11.1 曾作为本地联动候选，未创建标签。本版纳入候选中的手机主机和个人昵称。核对 release 以 `git rev-parse v1.12.0^{}`、实际交付校验和[版本验收](V1.12.0.md)为准。

- 助手 UI 与模型预设入口为 `App.vue`、`AiDaily.vue`、`AiModelPicker.vue`、`AiSettings.vue`、`web/src/ai/config.ts`。模型目录与选择沿用 native bridge 的 `models.list` 和 `config.select`，存储用 Windows DPAPI 和安卓 KeyStore。已运行的请求保留原本选择。
- 引导操作的白名单在 `web/src/ai/household.ts`。AI 家庭操作的确认与回执分别接 PHP `AiHousehold.php` 和安卓 `HouseholdAiHousehold.kt`。普通页面操作使用自己的接口和权限，历史回执可继续核对。
- 局域网入口使用 `DeviceSync.vue`、安卓 `HouseholdSync.kt` 和 `HouseholdPhoneHost.kt`、Windows `SyncHost.cs`。手机显示二维码时只监听私网 IPv4，离开设备页或进入后台即关闭监听。使用 v1 帧／二维码与 v4 家庭快照。入站授权与传输回执存本机，设备绑定、AI 配置和聊天不参与同步。协议详见 [SYNC-PROTOCOL](SYNC-PROTOCOL.md)。
- 下一次验证先检查实际 [构建指南](BUILDING.md)、[用户指南](USER-GUIDE.md) 和交付目录。合成浏览器、原生自动化与实体机情况分别核对。日志在本机 `.release/v112-*`，缺失时按文档重跑。
