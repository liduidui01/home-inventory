# 家中物品

供小家庭使用的独立收纳应用：物品、提醒、组合清单、设置。功能依据[“收起来”基础入门](https://shouqilai.cn/docs/basic)，源码与数据独立放在本仓库。

## 直接试用

当前环境已有 PHP，前端构建产物也已包含在 `public/app` 中：

```bash
./start-preview.sh
```

在本机浏览器打开 <http://localhost:8080/items>。首次启动生成少量演示物品，数据保存在 `data/preview`；再次启动会保留试用修改和导入的数据。终端按 Ctrl+C 停止。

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

到期及库存提示在打开应用时显示，页面可见时会自动刷新共享数据，填写弹窗期间保留草稿。保质期天数用于记录；有确切到期日时请直接填写到期日期。日均成本为购买总价除以从购买日到今天的天数（含购买当天，至少一天）。

## 修改源码

```bash
cd web
npm run dev
# 或生成可直接运行的前端产物
npm run build
```

首次安装前端开发依赖可在 `web` 内运行 `yarn install --frozen-lockfile`。Vite 开发服务把 API 代理到本机 8080，需要同时启动 PHP 服务。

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
python3 test/browser.py
npm --prefix web run build
```

测试使用临时空库，不连接工作数据。浏览器测试使用 WSL 中已安装的 Windows Chrome 和独立临时配置，结果在 `/tmp/household-browser.html` 与 `/tmp/household-browser.png`。

## Windows 浏览器启动包

提供 Windows x64 免安装包：`dist/家中物品-Windows-x64-v1.0.0.zip`。完整解压到 Windows 本地可写目录，双击 `家中物品.exe` 会打开默认浏览器。使用时保留启动窗口，关闭窗口或按 Ctrl+C 停止本机服务。程序自动选择本机空闲端口，重复启动会打开已有实例。

包内自带 PHP、SQLite 和 Excel 读取组件，使用 Windows 系统浏览器。数据保存在解压目录的 `data` 中；发布包为空库，不含家庭数据或订单。现有家庭数据作为单独 JSON 备份，在设置中恢复即可迁移。

使用离线运行时重新构建：

```bash
python3 scripts/build-windows.py --php-zip /path/to/php-x64.zip --vc-zip /path/to/vcredist-x64.zip
python3 test/windows_package.py
```

启动器源码在 `desktop/windows/Launcher.cs`，采用 .NET Framework 自带库，负责本机 PHP 服务、浏览器启动和退出清理。源码的 PHP 应用也可在 Linux/WSL 运行；此版本不含内嵌桌面窗口和 MSI 安装器。

## 版本记录

各版本的功能边界、交付文件校验值和标签用法见 [版本与标签](docs/RELEASES.md)。

## 来源与许可

前端初始样式参考了此前的家庭界面实现，保留 MIT 许可。产品功能依据上述公开文档独立实现；应用运行不需要旧 Grocy 仓库、其数据库、桌面包装或原版管理资源。
