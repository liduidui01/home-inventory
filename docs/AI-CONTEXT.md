# 当前开发上下文

更新 2026-11-19。新对话先读项目 AGENTS、[开发准则](DEVELOPMENT-PRINCIPLES.md)和本文。按[历史索引](DEVELOPMENT-HISTORY.md)核对用户决策、实际 Git 标签和产物。

## 当前用户意图

- 两端启动进入同一精简助手，手机底栏居中并支持中文听写。输入框旁提供附件、写入模式和模型选择。先识别标准文件、复用本机导入，非标准附件由用户选定模型提取并标明来源。写入默认先批准，可随时换成直接写入。常规删除物品用归档，永久删除保留确认。
- AI 为日常主入口。同一个助手能记库存、找物品、管理位置分类、准备待办及清单，开发阶段允许它合理分类、补齐已约定的默认值并提出整理办法。纸巾和普通暖宝宝优先复用日用品分类，缺少合适分类时创建。购买日未知时用当天，数量和有效期未知时由用户补充。
- 两端启动先进入助手，键盘 Ctrl／⌘ + K 直达聊天，搜索留在物品页。视觉方向为清新、圆润的浅色界面。正常写入、回执和撤销由真实业务接口完成。永久删除、整库恢复和设备权限操作由助手准备入口，用户在对应页面确认。
- 当前要求将已配置的 Cherry 和 HX 固定为只编辑密钥并可查看地址协议。旧配置的 HX 使用统一显示名。助手只从目录选择模型。概览和助手新对话使用 Ins 家居简笔画，图标与浅色界面统一。升级保留已有配置与当前连接。
- 用户希望添加适合现有布局的 Ins 家居简笔画，并统一桌面与左上角应用标志。物品、清单与待办的引导采用同一留白、图文比例和浅色图底。日常数据界面仍按任务组织。
- 手机之间在同一局域网扫码后双向传输，保留原 Windows 与安卓联动。接收端核对后整份覆盖，回退只恢复上一次覆盖前。家庭邀请停用，保留已加入成员、绑定与历史。昵称改同一成员编号，已有记录相应显示新昵称。
- 每版提交代码、测试及文档，建附注标签并归档该标签的源码。安装包、源码和说明集中在 dist/v版本。独立技能 ZIP 按需生成。用户数据、个人备忘、原签名、凭据及历史交付包均留原处。仓库不自动推送远程。

## 当前版本 v1.13.0

共享助手从 `web/src/views/AiDaily.vue` 进入。审批、附件分流、回执与写入在 `web/src/ai/daily.ts` 和 `attachments.ts`。PHP 和安卓使用同一份订单识别规则，两端标准导入共用设置路由。本机导入回执按家庭代次和请求编号保存。见 [v1.13.0](V1.13.0.md)。

预装包复用 v1.12.4 的空白设备初始化逻辑，常规包按原方式保存用户配置。授权代测中 Cherry 纯文字成功、图片超时，HX 的文字与图片返回 HTTP 403。实体安卓语音与真实账号图片能力需要进一步设备验证。

## v1.12.6 插图与图标

物品、清单和待办在空状态通过 `web/src/components/IllustratedEmpty.vue` 显示各自的线稿。助手和概览共用同一插画色底。`scripts/build-icons.py` 从生成的透明屋檐与抽屉线稿打包网页标志、Windows ICO 和 Android 自适应图标。Android versionCode 20，沿用原签名。验收和交付见 [v1.12.6](V1.12.6.md)。

## v1.12.5 连接设置与线稿

预置连接识别在 `web/src/ai/config.ts`，支持旧版沿用相同服务地址的配置。`AiSettings.vue` 提供密钥操作，`AiModelPicker.vue` 统一使用目录。原生凭据存储、家庭数据库与协议延续上一版。Android versionCode 19。交付和验收见 [v1.12.5](V1.12.5.md)。

## v1.12.4 小范围测试版背景

初始密钥由两端构建脚本从本机私有输入读取，原生端一次性写入已有的加密存储。`AiStore.cs` 和 `HouseholdAiStore.kt` 保存初始化标记，重启尊重对连接的后续编辑和移除。逐条删除在 `web/src/ai/daily.ts` 沿用加密历史写入，界面位于 `AiDaily.vue`。设置的可展开区共用 `SettingsDisclosure.vue`。Android versionCode 18。验收、边界和交付见 [v1.12.4](V1.12.4.md)。

## v1.12.3 Cherry 连接修复背景

Cherry · DeepSeek 已核对真实目录与生成，使用该分组返回的精确模型 ID，详见 [v1.12.3](V1.12.3.md)。选择预设、保存和目录自动选择集中在 `web/src/ai/config.ts` 与 `web/src/components/AiSettings.vue`。Windows 的 `desktop/windows/App.config` 显式启用系统默认 TLS 和强加密。旧编译器默认会使 Cherry 握手失败，已在原生组件上实际确认修复。Android versionCode 17。

## v1.12.2 连接修复背景

根据用户回退到 v1.8.0 能用的反馈修复 AI 连接，见[本版诊断与验收](V1.12.2.md)。Android versionCode 16，沿用签名。

- 实际可用的旧配置为 HX、Chat Completions、GPT‑6.1 Sol。升级应直接使用保存的接口、模型和密钥。新建 HX 默认走这条接口。HX · Codex 与 Cherry 仍支持 Responses。
- 原生层的 Codex 处理只作用于两个已知站点的 Responses 默认模式。完成才交出结构化回复，普通业务的校验层仍负责解析、预览和真实写入。失败后用户可切回 HX 的 Chat Completions；同一站点的两条 Bearer GPT 路径可保留原密钥。协议切换不重发聊天或测试请求。
- 设置表单在 `web/src/components/AiSettings.vue`，固定内容测试在 `web/src/ai/connection-test.ts`，请求构造在 `web/src/ai/protocol.ts`，原生传输在 `desktop/windows/AiHttp.cs`、`HouseholdAiHttp.kt`。可重放的测试使用合成服务。用户账号的真实生成结果及实体安卓体验仍待设备侧验证。
- 上版布局与交接见 [v1.12.1](V1.12.1.md) 和[设计约定](DESIGN.md)。联动入口见 [v1.12.0](V1.12.0.md) 和[局域网协议](SYNC-PROTOCOL.md)。交付入口见[用户指南](USER-GUIDE.md)、[构建指南](BUILDING.md)和[版本目录](DISTRIBUTIONS.md)。
