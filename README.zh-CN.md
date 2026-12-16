# 家中物品 · Home Inventory

[English](README.md) | **简体中文**

<img src="web/src/assets/home-inventory-web-icon.svg" width="72" height="72" alt="家中物品网页图标" />

基于 **Vue 3、TypeScript、PHP 和 SQLite** 的家庭物品管理应用，提供 Windows 独立桌面端和 Android 离线端。围绕“放在哪里、还剩多少、什么时候该处理”，实现物品收纳、库存管理、到期提醒、家庭清单和 AI 辅助整理。

Windows 使用 **C#／WinForms + CefSharp** 承载界面和本机服务，Android 使用 **Capacitor + Kotlin** 连接原生业务与本地数据库。基础功能可在本机使用，AI 功能按用户配置连接模型服务。

**Android v1.21.0 · Web 和 Windows v1.20.0** · 开发迭代中 · **MIT License**

[使用指南](docs/USER-GUIDE.md) · [构建与验证](docs/BUILDING.md) · [版本记录](docs/DEVELOPMENT-HISTORY.md) · [交付目录](docs/DISTRIBUTIONS.md)

## 项目特点

- **以家庭收纳为中心**：记录位置、分类、数量、照片和日期，查找与使用物品时同步维护库存。
- **本地保存**：基础功能不依赖云账号，支持完整备份和局域网设备联动。
- **AI 参与实际管理**：支持自然语言登记、库存查询、事项和清单管理，并通过业务接口执行操作、核对结果。
- **按设备设计界面**：Windows 和安卓各有入口、导航与布局，共用 Vue 业务能力，分别接入 PHP 和安卓原生数据。

## 已实现的功能

| 功能 | 实现内容 |
|---|---|
| 物品与库存 | 新增、编辑、照片、搜索筛选、使用扣减、库存下限、快速用量／补货、安全撤销、批量移动／分类、归档恢复和变更记录 |
| 查找与草稿 | 浏览器首页按多个关键词查找本机物品，物品页可预览筛选结果和保存视图。安装版助手可查库存、事项和清单；物品、事项、清单及照片支持本机草稿恢复 |
| 收纳资料 | 管理位置、分类、品牌、标签、状态和单位；分类可配置展示字段与自定义字段 |
| 日期与成本 | 购买日期、到期日期、保质期、提前提醒、提醒时刻、购买总价和日均成本 |
| 提醒与日历 | 查看到期及库存不足；记录可选日期、提醒和重复的待办，手机可滑动切周或切月，电脑日历可用方向键切换日期，支持排序和撤销 |
| 清单与穿搭 | 出门、旅行等组合清单，关联物品、勾选及重置，按衣物部位整理穿搭组合 |
| 个人署名 | 在设置修改昵称，同一成员的历史记录随昵称更新 |
| 文件与备份 | Excel 订单导入、CSV／JSON 导入导出、含图片的完整家庭备份与恢复 |
| 设备联动 | 安卓手机之间、Windows 与安卓之间支持扫码绑定和双向整库覆盖，接收端可单步回退 |
| 安卓通知 | 本机离线到期通知，可设置提醒时间并管理通知权限 |
| AI 助手 | 登记与分类、查询、修改及归档、事项与清单管理、家庭整理问答、操作回执核对及撤销 |
| 主动分析 | 启动分析、“猜你想问”、可编辑习惯画像、连接测试，以及失败提示与重试 |

设备联动是**手动整份覆盖，不自动合并数据**。永久删除需要确认；归档保留恢复入口。

Windows 启动进入 **AI 助手**，从侧栏直达概览、物品、待办和清单。安卓启动进入 **待办**，可以按日、周或月查看安排与库存记录，底栏左侧是「待办／助手／物品」，右侧「＋」随页面切换，可新增待办、新对话或物品。待办可只填名称，安卓长按拖动，也能从更多操作调整顺序。安卓助手先显示会话列表，进入对话后使用全屏输入区。两端都支持离线中文听写和「猜你想问」。安卓建议仅在新对话显示，结合近期记录和画像。安卓答案支持 Markdown、复制和查看用量。对话能附加图片和文件，标准订单或表格在本机校验导入。

## AI 助手能做什么

可以直接描述需求：

```text
买了2包纸巾和3片暖宝宝，都放在客厅柜子里。
家里有什么吃的？哪些东西需要补货？
明年元旦换滤芯，再建一个带钥匙和雨伞的出门清单。
刚才登记了什么？那次补货成功了吗？
```

- 根据名称和上下文选择分类：优先复用已有分类，没有合适分类时创建；未说明购买日期时默认当天。
- 通过本机业务接口查询、预览、保存和核对结果；日常新增可以直接登记，修改及家庭整理等按界面流程确认，并提供适用的撤销入口。
- 助手从目录选连接和模型。已配置的 Cherry 和 HX 在设置中集中更换密钥；其他连接可选择 DeepSeek 官方、ChatGPT（OpenAI API）或自定义中转站。
- 在设置中编辑习惯画像，保存的修订用于后续对话、整理和查询回答，自动摘要不会覆盖用户修订。
- 自动分析开启时，打开应用先分析近期记录。数据或话题变化时，近期更新至少间隔 15 分钟活跃时间。Windows 另每累计一小时活跃使用分析一次全库。安卓可在对话里主动请求同类分析。

内置 AI 连接在 Windows／Android 安装版提供，需要自行配置服务地址、模型及密钥，并可能产生所选服务的模型费用。分析会使用库存、近期操作、聊天和偏好；分析内容不含照片和成员资料。可关闭自动分析，基础收纳功能仍可独立使用。

## 技术栈与结构

| 部分 | 技术 | 职责 |
|---|---|---|
| 共享前端 | Vue 3、TypeScript、Vue Router、Vite | 页面、表单、状态展示与 AI 交互流程 |
| Web／Windows 业务 | PHP、PDO SQLite | 家庭数据、事务、导入导出、业务 API 与操作回执 |
| Windows 桌面 | C#、.NET Framework 4.8、WinForms、CefSharp／CEF | 独立窗口、本机 PHP 进程、文件对话框、设备联动及 AI 原生桥 |
| Android | Capacitor 8、Kotlin、Android WebView、SQLite | 离线业务、数据库、通知、扫码、设备联动及 AI 原生桥 |
| AI 请求与保存 | Windows 原生 HTTP／DPAPI；Android OkHttp／Android Keystore + AES-GCM | 模型请求与本机 AI 配置、聊天和画像的加密保存 |
| 构建与检查 | Python、PHP 测试脚本、浏览器检查、Android 单元测试 | 平台打包、隔离验证及交付校验 |

```mermaid
flowchart TD
    UI["共享 Vue / TypeScript 界面"]
    UI --> WEB["Web / Windows：PHP 业务 API"]
    UI --> ANDROID["Android：Capacitor + Kotlin 原生业务"]
    WEB --> DB1["本机 SQLite"]
    ANDROID --> DB2["安卓本地 SQLite"]
    UI --> AI["Windows / Android 原生 AI 桥"]
    AI --> MODEL["用户选择的模型服务"]
```

安卓业务在本机执行，不需要手机另行运行 PHP 服务。Windows 安装版自带所需 PHP 和内嵌浏览器运行组件，用户使用安装包时无需安装前端开发工具。

## 快速开始

### 使用安装包

安卓 ARM64 安装包、离线指南和对应源码在 `dist/v1.21.0/`。Windows x64 安装包和本地 HTML 预览仍在 `dist/v1.20.0/`。

- Windows：Windows 10／11 64位，.NET Framework 4.8。退出旧程序后运行 MSI 升级。
- Android：Android 8.0及以上，arm64设备；使用原签名 APK 覆盖升级。

`dist` 不随 Git 分发，也不包含在源码归档中。这里只说明本地交付位置，未提供在线下载地址；具体目录和文件见[交付说明](docs/DISTRIBUTIONS.md)。首次使用见[简明指南](docs/USER-GUIDE.md)。

### 从源码启动

环境要求：PHP 8.1+、PDO SQLite；Excel 订单导入另需 zip、XMLReader 和 SimpleXML 扩展。PHP运行部分无需 Composer 安装步骤。仓库包含 `public/app` 前端构建产物，可直接启动。

在 Linux／WSL 中进入项目目录，选择一种启动方式：

```bash
# 使用独立演示数据，适合先体验
./start-preview.sh

# 或启动自己的空白家庭数据
./start.sh
```

两种方式默认使用本机8080端口，运行其中一种即可。打开终端输出的**完整地址**，其中包含本次本机管理凭据；按 Ctrl+C 停止服务。

预览数据在 `data/preview/`，再次启动会保留预览修改；正常数据默认在 `data/household.db`。可以用 `HOME_INVENTORY_DATA` 指定其他本地数据目录，时区可用 `HOME_INVENTORY_TIMEZONE` 设置，默认 `Asia/Shanghai`。

### 开发前端

前端开发另需 Node.js 和 npm；所需版本以所使用 Vite 版本的要求为准。

```bash
cd web
npm ci
npm run dev
```

Vite 开发服务将 API 请求代理到 `127.0.0.1:8080`，需要同时启动 PHP 服务。构建前端：

```bash
npm --prefix web run build
```

上面的构建命令在**项目根目录**运行，输出到 `public/app`。修改原生桥或原生业务后，还需要重新构建对应平台安装包。

## 数据与隐私

| 使用方式 | 默认数据位置 |
|---|---|
| 源码运行 | 项目 `data/`，预览数据位于 `data/preview/` |
| Windows 安装版 | `%LOCALAPPDATA%\HomeInventory\data` |
| Windows 便携模式 | 程序目录下的 `data/` |
| Android | 应用内部私有目录 |

Windows 卸载默认保留家庭数据。完整备份包含物品、照片、清单、归档及操作历史；AI 连接、聊天与画像按设备保存，不随家庭备份或设备联动迁移。

基础家庭数据本地保存。启用 AI 后，相应请求内容会发送给用户配置的模型服务。源码、常规安装包和发布日志均排除个人数据库、密钥和签名密码。

## 开发、构建与验证

主要目录：

```text
web/src/           共享前端与 AI 交互
server/            PHP 家庭业务、数据模型与 API
public/app/        可直接使用的前端构建产物
desktop/windows/   Windows 启动器、桌面窗口及原生桥
web/android/       Android 工程及 Kotlin 原生实现
skills/            内置家庭整理技能源码
scripts/           构建、导出及演示数据工具
test/              业务、前端、原生与安装检查
docs/              用户指南、开发准则与版本记录
```

基础检查示例，在项目根目录运行：

```bash
python3 test/api.py
python3 test/order_import.py
python3 test/store.py
npm --prefix web run typecheck
```

浏览器、Windows桌面、安装器及安卓检查依赖相应平台工具。Windows相关脚本使用已有 Windows／WSL 工具和隔离数据；Android构建需要对应SDK／JDK、工具缓存及发布签名。源码中不包含个人签名和本机构建材料。

完整命令、离线构建参数及验证环境见[构建与验证文档](docs/BUILDING.md)。本版安卓验证范围见[版本验证记录](docs/V1.21.0.md)。macOS与Linux可在具备依赖的环境中运行源码。

## 文档与贡献

- [用户指南](docs/USER-GUIDE.md)：日常操作、AI示例、备份与设备联动。
- [AI连接配置指南](docs/AI-CONNECTION-GUIDE.md)：接口、密钥、模型目录与常见连接问题。
- [开发历史](docs/DEVELOPMENT-HISTORY.md)：功能演进、决策变化和版本入口。
- [项目协作规则](AGENTS.md)与[开发准则](docs/DEVELOPMENT-PRINCIPLES.md)：开发方向、验证及提交约定。
- [当前开发上下文](docs/AI-CONTEXT.md)：接续开发时的最新状态与注意事项。

提交问题时，请附上应用版本、平台、复现步骤和错误信息，并去除私人数据与密钥。修改代码前阅读项目规则，按影响范围验证；版本交付需要提交代码、测试和说明，并创建对应的Git附注标签。

## 许可证与来源

项目采用 [MIT License](LICENSE)。仓库保留的其他许可见 [LICENSE.md](LICENSE.md)及 [licenses/](licenses/)，第三方组件按其各自许可分发。

项目以家庭收纳场景为核心，功能来源与历史参考记录保留在既有版本文档和Git历史中。当前应用使用本仓库的界面及业务实现，运行不依赖旧Grocy安装包或其数据库。
