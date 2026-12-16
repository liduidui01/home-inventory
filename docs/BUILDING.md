# 开发、构建与验证

以下保留源码开发、平台构建与本机验证细节。项目概览见[README](../README.md)，使用方法见[用户指南](USER-GUIDE.md)。文中的离线构建材料、签名和工具缓存需要开发者自行准备，不随Git或源码包提供。

## 修改源码

新对话接手时，先读 [项目协作规则](../AGENTS.md)、[开发准则](DEVELOPMENT-PRINCIPLES.md)和[当前开发上下文](AI-CONTEXT.md)，再按[开发历史索引](DEVELOPMENT-HISTORY.md)查看相关记录：当前开发阶段优先扩展 AI 的家庭管理能力，允许合理推断、主动建议和自动创建所需分类，再根据用户反馈修正。准则中的待实现需求不代表当前安装包已支持。

每个版本验收后必须提交代码并创建对应的Git附注标签，源码包从发布提交归档；提交、标签和校验核对完成后再交付。本地版本归档不自动推送远程。

```bash
cd web
npm run dev
# 或生成可直接运行的前端产物
npm run build
```

首次安装前端开发依赖可在 `web` 内运行 `npm ci`。Vite 开发服务把 API 代理到本机 8080，需要同时启动 PHP 服务。

本地单文件预览可用 `npm --prefix web run build:preview` 生成。打开 `dist/家中物品-界面预览.html` 即可浏览预置示例，也可在命令末尾加 `-- ../dist/文件名.html` 指定输出。构建时复用预览种子脚本和临时 SQLite 数据库，查看时只需浏览器。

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

## v1.17.0 待办和跨页面体验

`python3 test/v117_workflows.py` 验证受回执保护的新增、排序、完成、撤销和备份预检。`python3 test/v117_browser.py` 检查桌面正常入口。`npm --prefix web run build:android` 后运行 `python3 test/v115_android_ui.py`，验证安卓触控、日历、待办、助手与物品流程。部署相关验证及范围见 [v1.17.0](V1.17.0.md)。

## v1.16.0 状态变化与性能

用 `python3 test/v115_android_ui.py` 检查最终安卓界面及冷启动回执。用 `python3 test/windows_desktop.py` 验证实际 Windows CEF 交互。性能对照用 `python3 test/ui_performance.py --items 5000 --output .release/motion.json`，可通过 `--web-assets` 指定从旧标签归档的前端目录，在相同宿主和合成数据下比较。设备和采样范围见 [v1.16.0](V1.16.0.md)。

## 安卓安装包

使用 `dist/v1.21.0/家中物品-安装包-Android-arm64-v8a-v1.21.0.apk`，可在 Android 8.0 及以上独立离线管理物品与导入标准订单或表格。

构建使用 `python3 scripts/setup-android.py` 与 `python3 scripts/build-android.py`，工具链和密钥分别保存在项目忽略目录 `.release/android-tools`、`.private/android-signing`。详见 [当前安装与使用](V1.10.0.md) 和 [设备联动说明](V1.4.0.md)。

### 安卓物品界面对照

`python3 test/android_inventory_performance.py .release/v1210-android-baseline .release/android-web` 依次加载两个安卓前端目录。前者为从 v1.20.0 安装包 `assets/public/` 取出的基线，后者为当前构建。也可省略参数只测当前构建。脚本在隔离的 Chrome 里使用 393 × 873 视口和 5,000 条合成库存，用浏览器的实际绘制帧计时。测试范围与数字见 [v1.21.0](V1.21.0.md)。

安卓单独迭代时，可运行 `npm --prefix web run build -- --outDir ../.release/v1210-shared-web`，再设置 `HOME_INVENTORY_TEST_WEB="$PWD/.release/v1210-shared-web"` 运行共用界面测试，保留原来随源码分发的 `public/app`。

### 安卓构建与实机故障排查

以下命令从 `home-inventory` 仓库根目录运行。用户已授权在其手机连入时自动覆盖安装本轮最终包。先用 `python3 scripts/build-android.py` 构建并校验签名，核对签名和上一版一致。用 `python3 test/v115_android_ui.py` 验收同一次构建的前端。

| 现象 | 已验证的处理 |
|---|---|
| Gradle 启动本地文件锁服务时报 `Could not determine a usable wildcard IP` | 在受限环境中遇到此报错。经宿主授权后，同一工具链在宿主上以离线方式完成构建和测试，无需重装 SDK。 |
| 深色截图中背景已变深，部分标题和图标仍停在浅色模式的颜色 | 虚拟时钟下切换主题时可取到过渡帧。截图在启动前设好深色，另用实际帧计时切换主题，250ms 后核对物品正文和工具栏颜色。 |
| Windows 识别 Redmi K80，默认 `adb devices` 却为空 | 先用 Windows `adb.exe server-status` 查服务操作系统。默认 5037 在 WSL 环境可能连到 Linux 服务。Windows ADB 用独立的 5047 端口；手机解锁并把 USB 用途切到「文件传输」，在手机上接受系统调试授权。 |
| Windows ADB 读取中文名 APK，`--no-streaming` 报 `/data/local/tmp/./. ... Is a directory` | 用 `wslpath -w` 转成 Windows 路径，再用 `install --streaming -r`。已用原签名完成 K80 覆盖升级。 |
| K80 上 `shell input swipe` 报 `INJECT_EVENTS` | 由用户手动触摸，ADB 继续只读核对。部分选字手柄不会出现在 `uiautomator` 树中，可从 `dumpsys window` 的应用窗口归属及标题区域截图确认。 |
| 在受限 WSL 中 ADB 无法监听本机端口，或 Windows 进程报 `UtilBindVsockAnyPort` | 按宿主流程仅为需要本机连接的命令申请运行授权。模拟器使用项目自己的 5039 服务，Windows 实机使用 5047。 |
| API 26 模拟器里 WebView 已加载，但系统触摸迟迟没到页面 | 先查看 `dumpsys window windows` 的 `mCurrentFocus`。曾实际遇到 `Application Not Responding: com.android.systemui` 遮挡家中物品。在项目专用模拟器点系统弹窗的「Wait」，待焦点返回家中物品再重测。 |
| Windows Chrome 预检偶发报 `Windows cannot yet reach the local browser-test server` | 本轮在多个本地任务同时运行时遇到一次，串行重跑同一测试通过。报错发生在 Windows 访问临时服务时，尚不能确定原因。先查服务状态并单独重跑，不能把预检失败当成页面断言结果。 |
| Web 常用页面改用动态导入后，375 × 400 助手输入框或发送键不可达 | 按需加载会改变组件样式进入页面的顺序。保留助手与常用页面同步导入。用 `python3 test/v121_frontend.py` 验证短窗口，再用 `python3 test/ui_performance.py --items 5000 --web-assets public/app` 对照切页和首次进入耗时。 |
| 浏览器测试过了日期后找不到固定场景的周期待办 | PHP 会从实际服务器日期推进已逾期的周期待办。回归从测试数据库读取完成后的 `due_date`，再打开实际的下次安排。 |
| Chrome 虚拟时钟下，拖过待办却偶尔到不了指定位置 | 先对比行的 `offsetTop` 和 `getBoundingClientRect()`。虚拟时钟可能把前一次交换的视觉位置停在旧坐标。模拟拖动的目标用排序容器位置加行布局偏移。 |

本机 Windows ADB 当前位于同一工作区的 `../shijian/.release/windows-adb/platform-tools/adb.exe`。手机以外的其他设备同时在线时，按用户已确认的设备标识精确选取。下例使用单台已确认连接的 Redmi K80。

```bash
household_adb=../shijian/.release/windows-adb/platform-tools/adb.exe
"$household_adb" -P 5047 start-server
"$household_adb" -P 5047 server-status
"$household_adb" -P 5047 devices -l
"$household_adb" -P 5047 -d shell getprop ro.product.marketname
"$household_adb" -P 5047 -d shell dumpsys package app.homeinventory | rg 'versionName=|versionCode='
household_version=$(python3 -c 'import json; print(json.load(open("web/package.json"))["version"])')
household_apk="$PWD/dist/v$household_version/家中物品-安装包-Android-arm64-v8a-v$household_version.apk"
"$household_adb" -P 5047 -d install --streaming -r "$(wslpath -w "$household_apk")"
"$household_adb" -P 5047 -d shell dumpsys package app.homeinventory | rg 'versionName=|versionCode='
```

覆盖安装后打开应用检查本轮功能。遇到设备离线、授权状态异常或签名不匹配，记录实际状态并保留手机上原有的应用和数据。

## Windows 安装包

推荐使用 `dist/v1.20.0/家中物品-安装包-Windows-x64-v1.20.0.msi`，双击后按中文向导安装，完成后从桌面或开始菜单打开“家中物品”独立窗口。默认只为当前用户安装，不需要手动解压。已有安装版退出应用后，可直接运行新安装包升级。

安装版程序默认位于 `%LOCALAPPDATA%\Programs\HomeInventory`，家庭数据库、会话及浏览器缓存独立位于 `%LOCALAPPDATA%\HomeInventory\data`。更新、修复和卸载程序均保留家庭数据。卸载通过 Windows“设置 → 应用”进行，重新安装后可继续使用保留的数据。现有家庭数据备份仍为安装包之外的独立 JSON 文件，可在设置中恢复，安装包不含个人数据。

从已有离线运行时构建安装包：

```bash
python3 scripts/build-windows.py --php-zip /path/to/php-x64.zip --vc-zip /path/to/vcredist-x64.zip --nuget-root /path/to/.nuget/packages --no-archive
python3 scripts/build-windows-installer.py
# 使用隔离身份和相同载荷演练，不改动本机已有真实安装
python3 test/windows_installer.py dist/v1.20.0/家中物品-安装包-Windows-x64-v1.20.0.msi --isolated --upgrade-from dist/v1.19.2/家中物品-安装包-Windows-x64-v1.19.2.msi
```

安装包使用本机已有的 WiX Toolset 3.14，不下载或安装构建工具。安装测试使用临时目录、空数据和合成物品，检查快捷方式、独立窗口、修复、卸载保留数据及重新安装；检测到已有安装或同名快捷方式时会拒绝覆盖。升级检查从旧安装包的实际运行时读取数据库结构和导出格式，避免将结构 5 的旧版误判为结构 4 样本。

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


## 安卓时间线与对话验证

运行 `npm --prefix web run build:android` 生成安卓界面，然后运行 `python3 test/v115_android_ui.py`。该测试使用 Windows Chrome 和临时数据，在六组视口模拟安卓界面与软键盘，覆盖模型选择、物品筛选和写入。设置 `HOME_INVENTORY_V115_SCREENSHOTS=1` 可生成本地截图。验收结果和实机范围见 [v1.15.4](V1.15.4.md)。

## v1.14.0 Windows 离线听写

Windows 构建还需要官方 NuGet 的 Vosk 0.3.38、NAudio.Core 2.2.1 和 NAudio.Wasapi 2.2.1。保留原始 `.nupkg` 文件名，放到 `.release/windows-speech`，或用 `--speech-cache` 指定构建缓存。构建校验包的 SHA-256，只取 Windows x64 和 .NET Standard 资源。普通话模型与安卓共用官方归档和校验值。Windows 编译使用 .NET Framework 4.8 的 netstandard 引用程序集。

## v1.13.1 助手与正式安装包

两端从已有 `.private/ai-defaults-v1.12.4.json` 读取预置 Cherry 与 HX，亦可用构建参数 `--private-ai-defaults` 指向其他本机输入。Windows 使用 `--no-archive` 生成正式 MSI 载荷。安卓第一次构建使用 `python3 scripts/build-android.py --online` 获得固定版本的 Vosk 和 JNA，之后可离线重建。脚本校验 Vosk 中文模型归档的 SHA-256 和产物中的原生库及 16 KB 页对齐。原签名材料和私有连接输入留在本机。

使用 `python3 test/v121_frontend.py --assistant-flow` 验证附件与读写，用 `--startup-flow` 验证启动抢占、保留输入和局部错误。加 `--android-web .release/android-web` 使用安卓网页产物。原生测试见 [版本验收](V1.13.1.md)。

## v1.12.6 应用标志与前端验收

Web 由 Vite 打包 `web/src/assets/home-inventory-web-icon.svg`。改动该 SVG 后，导出整枚 256px 图标为 `home-inventory-icon.png`，将透明 `household-mark` 组裁切导出为 `home-inventory-mark.png`，保存到同一目录。运行 `python3 scripts/build-icons.py` 生成 Windows ICO、安卓前景、启动图和系统单色图。生成文件随源码提供。网页回归使用 `python3 test/v121_frontend.py`，插画空状态加 `--empty-states`，Android 网页资源加 `--android-web .release/android-web`。

## v1.12.4 小范围测试版

测试包在常规构建命令上添加 `--private-ai-defaults`，参数指向 `.private/` 中仅含 `hx_api_key` 和 `cherry_api_key` 两个字段的本机 JSON 文件。Windows 同时添加 `--no-archive`，然后把 `.release/windows-private-test/家中物品` 传给安装器构建脚本的 `--payload`。Android 沿用已有签名。构建输出在 `dist/v1.12.4/`，文件名标有“小范围测试”。

确认网页资源、日志、常规 Windows 和 Android 构建及标签源码均不含测试密钥。测试包的原生资源可被提取，只在用户确认的小范围内使用。原生和浏览器验收见[版本说明](V1.12.4.md)。

## v1.12.3 Cherry · DeepSeek

本版本沿用上一版的构建方式。运行 `python3 test/v112_ai_ui.py`、`python3 test/v181_ai_relay.py`，以及上方隔离安装命令。真实调用的授权、纯测试内容和结果记录在 [v1.12.3](V1.12.3.md)。

## v1.12.2 AI 连接回归验证

```bash
python3 test/v112_ai_ui.py
python3 test/v181_ai_relay.py
python3 test/v181_windows_relay.py
python3 test/windows_ai.py
python3 scripts/archive-source.py v1.12.2
```

较早的脚本名称沿用最初建立该测试的版本。两个原生端分别用合成提供方重放「目录可取、生成被拒」及 v1.8.0 的 HX Chat Completions 配置。Windows 升级演练使用隔离身份。具体范围见 [v1.12.2](V1.12.2.md)。

## v1.12.1 前端与发布验证

```bash
python3 test/v121_frontend.py
python3 test/v121_frontend.py --android-web .release/android-web
python3 test/v112_ai_ui.py
python3 test/order_import_browser.py
python3 scripts/archive-source.py v1.12.1
```

归档命令在提交并创建附注标签后运行。安卓测试使用与最终 APK 对应的 Web 资源和合成原生桥。验证记录见 [v1.12.1](V1.12.1.md)。

## v1.12.0 验证与归档

在已有离线构建环境中运行 `python3 test/v112_ai_ui.py`、`python3 test/windows_sync.py`、`python3 test/windows_sync_browser.py`，以及安卓 `./gradlew --offline testReleaseUnitTest lintRelease`。安装包继续使用隔离升级测试。源码从已完成的附注标签运行 `python3 scripts/archive-source.py v1.12.0`。具体结果见[版本说明](V1.12.0.md)。

## v1.11.0 最终验证与归档

```bash
python3 test/v111_ui.py
HOME_INVENTORY_V111_PLATFORM=android HOME_INVENTORY_V111_WEB=.release/android-web python3 test/v111_ui.py
HOME_INVENTORY_MOBILE_ONLY=1 HOME_INVENTORY_V111_PLATFORM=android HOME_INVENTORY_V111_WEB=.release/android-web python3 test/v111_ui.py
HOME_INVENTORY_SKIP_UI_CAPTURES=1 python3 test/v111_android_shell_ui.py
python3 test/v111_release.py --with-source
# 发布代码提交并创建附注标签后，从Git对象归档
python3 scripts/archive-source.py v1.11.0
```

原生Android单元和lint在已有工具环境中运行`./gradlew --offline testReleaseUnitTest lintRelease`。界面测试记录资源散列，安卓测试要求与最终APK资源一致；改动生产源码后需要重新构建和绑定验证，不能复用旧截图。Windows MSI测试继续使用`--isolated`及独立审计目录，不能覆盖真实安装身份。完整证据和限制见本版验证记录。
