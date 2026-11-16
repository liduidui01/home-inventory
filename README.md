# 家中物品

供小家庭使用的独立收纳应用：物品、提醒、组合清单、设置。功能依据[“收起来”基础入门](https://shouqilai.cn/docs/basic)，源码与数据独立放在本仓库。

## 发布产物

交付按版本保存在 `dist/v版本号/`，当前版本为 `dist/v1.9.1/`。同版本安装包、源码、说明和校验文件放在一起；目前只保留v1.8.0及之后版本；个人备份已按用户要求删除，独立AI技能ZIP不再随版交付。旧Grocy安装包也已按用户要求删除。完整目录约定见[产物目录说明](docs/DISTRIBUTIONS.md)。

## 用户使用说明

第一次使用先看[简明使用指南](docs/USER-GUIDE.md)。当前交付目录还提供可双击打开的[离线网页说明](dist/v1.9.1/使用说明-v1.9.1.html)和[纯文本说明](dist/v1.9.1/使用说明-v1.9.1.txt)，涵盖当前版本的日常功能与AI使用场景。

## 直接试用

当前环境已有 PHP，前端构建产物也已包含在 `public/app` 中：

```bash
./start-preview.sh
```

在本机浏览器打开脚本输出的完整地址（包含本次启动的本机管理凭据）。首次启动生成少量演示物品，数据保存在 `data/preview`；再次启动会保留试用修改和导入的数据。终端按 Ctrl+C 停止。

开始空白使用：

```bash
./start.sh
```

默认数据保存在 `data/household.db`，也可通过 `HOME_INVENTORY_DATA` 指定其他数据目录。启动前先停止占用 8080 的预览服务。

运行要求：PHP 8.1+、PDO SQLite；读取 Excel 订单还需要 PHP 的 zip、XMLReader 和 SimpleXML 扩展（当前环境已具备）。当前已在 PHP 8.5.10 验证。时区默认 `Asia/Shanghai`，可通过 `HOME_INVENTORY_TIMEZONE` 设置。运行时使用 PHP 和 SQLite，无 Composer 安装步骤。

## 功能

- 位置、分类、状态、标签、品牌的添加、编辑和删除；已有物品可随选项重命名更新。
- 物品登记、搜索、多条件筛选、使用扣减、归档、恢复与变更记录。
- 每个分类选择自己的常用字段，支持文字、数字、日期类型的专属字段。
- 到期日、逐条提前提醒天数、购买时间、保质期、购买总价、使用季节；日均成本自动计算。
- 首页四个快捷面板：家中物品、到期提醒、库存不足、已归档。
- 一次性事项、续期及按天/周/月/年重复的事项，完成后安排下次日期。
- 组合清单可关联物品，也可手写项目；逐项勾选、自动保存、重置复用。
- 家庭成员邀请加入同一实例，共享物品、事项和清单，变更记录保留成员昵称。本机体验可在无痕窗口打开邀请链接。
- Excel 订单多文件全量导入，关键词分类、购买日期和数量识别，未分类兜底与重复保护。
- 当前物品 CSV、CSV/JSON 批量导入、全部数据 JSON 备份与恢复；失败时整批回滚。详见 [订单导入说明](docs/ORDER-IMPORT.md)。

安卓可开启离线系统到期通知，每条记录可设置提醒时刻；到期及库存提示在页面显示，页面可见时会自动刷新共享数据，填写弹窗期间保留草稿。保质期天数用于记录；有确切到期日时请直接填写到期日期。日均成本为购买总价除以从购买日到今天的天数（含购买当天，至少一天）。

v1.9.1 增加启动自动分析、全局连接失败提示、可编辑习惯画像和助手连接测试，并简化模型选择与设置布局。见 [v1.9.1 安装与使用](docs/V1.9.1.md)。

v1.8.2 增加内置家庭整理问答、完整草稿确认与整批撤销，连接测试结果就近显示，提醒物品可直接编辑并返回原列表。见 [v1.8.2 安装与使用](docs/V1.8.2.md)、[AI 连接配置指南](docs/AI-CONNECTION-GUIDE.md)。

v1.8.1 增加 GPTCH／HX 接入预设、Anthropic Messages、Codex 模型目录与分步配置，改进聊天布局并提供可离线下载的配置指南。见 [v1.8.1 安装与使用](docs/V1.8.1.md)、[AI 连接配置指南](docs/AI-CONNECTION-GUIDE.md)。

v1.8.0 增加统一 AI 助手、模型与思考设置、流式回复、库存查询及确认后修改／归档；安卓新增收纳首页、找物筛选、五项底栏和键盘／返回键适配。见 [v1.8.0 安装与使用](docs/V1.8.0.md)。

v1.7.0 增加内置 AI 日常登记和家庭初始化：信息完整时直接新增，初始化先核对路径再确认；支持本机加密配置／聊天、原编号核对和最近一批撤销。显示方式改为下拉直接切换。见 [v1.7.0 安装与使用](docs/V1.7.0.md)。

v1.6.1 优化手机和电脑的排序、显示方式与设置布局，物品日历支持直接选择年份和月份。schema4、完整备份v4和既有权限保持兼容。见 [v1.6.1 说明](docs/V1.6.1.md)。

v1.5.0 增加批量归档与删除、购买/更新排序、自定义常用单位、安卓离线通知、两端AI家庭整理导入及单张主图。图片参与完整备份和覆盖前恢复。使用方法和版本兼容见 [v1.5.0 说明](docs/V1.5.0.md)。

v1.4.0 增加安卓离线应用、扫码绑定、局域网双向手动覆盖与单份恢复点；电脑直接作为管理端，可撤销邀请、移除成员与解绑设备，并调整归档确认及列表。安装和使用见 [v1.4.0 说明](docs/V1.4.0.md)，既有性能对比见 [v1.3.0 记录](docs/V1.3.0.md)。

v1.3.1 统一页面、窗口和 Windows 快捷方式的“屋檐＋收纳盒”图标，修整字体、按钮和导入提示的对齐，并明确右上角“刷新数据”的用途。见 [v1.3.1 修改与验证](docs/V1.3.1.md)。

## 修改源码

新对话接手时，先读 [项目协作规则](AGENTS.md)、[开发准则](docs/DEVELOPMENT-PRINCIPLES.md)和[当前开发上下文](docs/AI-CONTEXT.md)，再按[开发历史索引](docs/DEVELOPMENT-HISTORY.md)查看相关记录：当前开发阶段优先扩展 AI 的家庭管理能力，允许合理推断、主动建议和自动创建所需分类，再根据用户反馈修正。准则中的待实现需求不代表当前安装包已支持。

每个版本验收后必须提交代码并创建对应的Git附注标签，源码包从发布提交归档；提交、标签和校验核对完成后再交付。本地版本归档不自动推送远程。

```bash
cd web
npm run dev
# 或生成可直接运行的前端产物
npm run build
```

首次安装前端开发依赖可在 `web` 内运行 `npm ci`。Vite 开发服务把 API 代理到本机 8080，需要同时启动 PHP 服务。

主要目录：

```text
server/        数据模型、SQLite 建表与家庭 API
web/src/       Vue 3 / TypeScript 源码
public/app/    当前前端构建产物
router.php     本机 PHP 启动路由
scripts/       明确标记的独立体验数据
start*.sh      本机启动命令
test/          临时数据库 API 测试与真实浏览器测试
docs/          功能验收对照
```

## 验证

```bash
python3 test/api.py
python3 test/order_import.py
python3 test/backend_quality.py
python3 test/store.py
python3 test/browser.py
python3 test/order_import_browser.py
python3 test/browser_quality.py
npm --prefix web run build
```

测试使用临时空库，不连接工作数据。浏览器测试使用 WSL 中已安装的 Windows Chrome 和独立临时配置，结果在 `/tmp/household-browser.html` 与 `/tmp/household-browser.png`。

## 安卓安装包

使用 `dist/v1.9.1/android-arm64v8.apk`，可在 Android 8.0 及以上独立离线整理物品。电脑先开启设置中的设备联动，手机扫码后由电脑确认，之后可手动上传或下载覆盖。完整 JSON 备份可单独迁移；手机首版的表格导入放在电脑完成。

构建使用 `python3 scripts/setup-android.py` 与 `python3 scripts/build-android.py`，工具链和密钥分别保存在项目忽略目录 `.release/android-tools`、`.private/android-signing`。详见 [当前安装与使用](docs/V1.9.1.md) 和 [设备联动说明](docs/V1.4.0.md)。

## Windows 安装包

推荐使用 `dist/v1.9.1/家中物品-安装包-Windows-x64-v1.9.1.msi`，双击后按中文向导安装，完成后从桌面或开始菜单打开“家中物品”独立窗口。默认只为当前用户安装，不需要手动解压。已有安装版退出应用后，可直接运行新安装包升级。

安装版程序默认位于 `%LOCALAPPDATA%\Programs\HomeInventory`，家庭数据库、会话及浏览器缓存独立位于 `%LOCALAPPDATA%\HomeInventory\data`。更新、修复和卸载程序均保留家庭数据。卸载通过 Windows“设置 → 应用”进行，重新安装后可继续使用保留的数据。现有家庭数据备份仍为安装包之外的独立 JSON 文件，可在设置中恢复，安装包不含个人数据。

从已有离线运行时构建安装包：

```bash
python3 scripts/build-windows.py --php-zip /path/to/php-x64.zip --vc-zip /path/to/vcredist-x64.zip --nuget-root /path/to/.nuget/packages --no-archive
python3 scripts/build-windows-installer.py
# 使用隔离身份和相同载荷演练，不改动本机已有真实安装
python3 test/windows_installer.py dist/v1.8.2/家中物品-安装包-Windows-x64-v1.8.2.msi --isolated --upgrade-from dist/v1.8.1/家中物品-安装包-Windows-x64-v1.8.1.msi
```

安装包使用本机已有的 WiX Toolset 3.14，不下载或安装构建工具。安装测试使用临时目录、空数据和合成物品，检查快捷方式、独立窗口、修复、卸载保留数据及重新安装；检测到已有安装或同名快捷方式时会拒绝覆盖。

Windows 启动器遵循 `HOME_INVENTORY_DATA` 环境变量指定的本地数据目录；安装模式默认使用用户数据目录，便携模式默认使用程序旁的 `data`。此变量也供隔离测试使用。

## Windows 免安装包

v1.8.0之前的历史免安装交付包已按用户要求删除，当前版本使用上方MSI。下面保留便携模式的运行与构建说明。完整解压到 Windows 本地磁盘的可写目录后，双击 `家中物品.exe`，直接显示应用窗口。关闭窗口会释放内嵌浏览器并停止本机服务；重复启动会切换到已有窗口。启动不会打开默认浏览器或显示命令行窗口。

包内包含 CefSharp/Chromium Embedded Framework 内嵌浏览器、PHP、SQLite 和 Excel 读取组件，不调用旧 Grocy 或 nginx，也无需安装 Node、PHP。运行系统为 Windows 10/11 64 位及 .NET Framework 4.8。自带浏览器内核，因此包大小高于此前的外部浏览器启动版。

此便携版不从 WSL 路径或网络共享目录启动；Windows 访问 WSL 共享目录的 SQLite 文件时，实测出现文件锁错误。启动器会直接提示复制到 Windows 本地磁盘。该限制不影响在 Linux/WSL 中使用本机 PHP 运行源码。

数据保存在解压目录的 `data` 子目录中，包默认不含试用数据或个人订单。用户自行导出的家庭备份应与ZIP分开保存；在桌面版的设置中恢复即可迁移，也可以继续从预览导出备份。更新前先备份，保留自己的 `data` 文件夹。内嵌浏览器缓存位于 `data/cef-userdata`，不会进入完整 JSON 备份。导出备份和 CSV 时会显示原生文件保存对话框。

源码运行不限定 Windows；当前亦在 Linux/WSL 验证。macOS 和 Linux 的桌面启动包尚未制作。Windows 和安卓应用支持局域网手动覆盖及单份覆盖前恢复；开启方式和数据规则见 v1.4.0 说明。

使用离线 PHP 与 VC 运行时压缩包重新构建（Windows 或 WSL）：

```bash
python3 scripts/build-windows.py --php-zip /path/to/php-x64.zip --vc-zip /path/to/vcredist-x64.zip --nuget-root /path/to/.nuget/packages
python3 test/windows_package.py
python3 test/windows_desktop.py
python3 test/windows_native.py
```

Windows 冒烟测试从 WSL 调用已有的 Windows PowerShell，在 Windows 本地临时目录复制一份空包，仅使用合成物品和订单数据；结束时清理该临时目录，不修改系统执行策略或权限。

本工作区的 PHP 与 VC 输入文件保存在项目本机忽略目录 `.private/windows-build-inputs/php.zip` 和 `.private/windows-build-inputs/vcredist.zip`，构建时分别传给 `--php-zip` 与 `--vc-zip`，不再依赖旧 Grocy 目录；CefSharp 151.3.240 与 CEF 151.3.24 来自已有 Windows NuGet 缓存。它们只用作构建材料，生成的包完全独立。脚本裁剪运行时和语言包、编译桌面窗口并生成文件清单与 SHA-256，不下载组件或修改系统配置。已有输出目录只要出现数据文件便拒绝覆盖。

启动器源码为 `desktop/windows/Launcher.cs`，内嵌窗口为 `DesktopWindow.cs`，采用与旧桌面项目相同的 WinForms＋CefSharp 方式承载现有页面。启动时自动选空闲本机端口；Windows Job Object 负责在退出时关闭自己的 PHP 服务。`--check` 只检查包内组件与 PHP 环境，不创建数据库；`--no-browser` 保留为不打开界面的后台验证模式，正常使用无需传参数。

## 版本记录

各版本的功能边界、交付文件校验值和标签用法见 [版本与标签](docs/RELEASES.md)。

## 来源与许可

前端初始样式参考了此前的家庭界面实现，保留 MIT 许可。产品功能依据上述公开文档独立实现；应用运行不需要旧 Grocy 仓库、其数据库、桌面包装或原版管理资源。
