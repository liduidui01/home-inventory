# 开发历史

## v1.0.0

2026-11-26，用户确认安卓独立包，支持文字、照片与桌面长按直达编辑器。界面以本机备忘的写入和回看为中心。分支从家中物品 v1.17.0 的 2187e8d 开始。

参考 Moodiary 的月份分组、日期轴和分类选中状态，实现时笺自己的版式与数据模型。 [Moodiary 时间线](https://github.com/ZhuJHua/moodiary/blob/v2.9.2/packages/feature/moodiary_diary/lib/src/presentation/widget/timeline_view.dart) · [Moodiary 安卓首页](https://github.com/ZhuJHua/moodiary/blob/v2.9.2/mobile/lib/app/home/diary_home_page.dart)

应用内固定新建，桌面有静态快捷项。按分类筛选和正文搜索，编辑备忘保留创建时刻。退出编辑后恢复单条草稿。系统选择的照片复制原件并生成缩略图，删除备忘时回收对应的本机照片。

### 验收

- Chrome 生产资源回归 19 项通过。覆盖分类、搜索、正文输入、中文合成输入、照片多选与原图查看、重开后的草稿与照片、媒体回收、同日倒序和紧凑视口。
- Android lint 通过，无错误。现有两条提示来自 Capacitor 生成的 Cordova 配置资源和 API 26 自适应图标资源，API 33 图标单独提供单色图层。
- 正式 APK 通过签名、应用标识、最低版本、权限、对齐及网页资源逐字节核对。API 26 模拟器安装正式包，启动时间线，并从已注册的静态快捷项分别冷启动和热启动编辑器，实见软键盘。实体机及各厂商桌面固定快捷项待验证。
