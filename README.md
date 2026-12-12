# 时笺

用时间线回看文字和照片，按自己的场景分类。时笺是 Android 8.0 及以上的本机备忘录。

- 打开应用点右下角「新建」，输入文字或选照片，再点「保存」。支持的桌面可长按时笺图标，点「新建备忘」直达编辑器。
- 点左上角打开分类，选择分类后，新备忘会预选该分类。用「管理分类」新建、改名或换色，删除分类时该分类的备忘会归到「未分类」。
- 首页周历左右滑动或点箭头可翻周，点「本周」可回到当前周。有备忘的日子标有圆点，点日期可回看当天。点「日历回看」或时间线上的月份可打开月历，再点月历顶部的年月即可跨年选月。手机竖屏时可下拉顶部短条收起日历。
- 日期、分类与搜索可以一起使用。点筛选标签旁的叉号可单独清除，回到相应的阅读位置。再点一次底栏当前页可回到顶部。在「我的 → 显示设置」可切换时间线的分类标签。
- 点右上角搜索当前范围的正文，结果会高亮第一个命中词。按搜索键可收起键盘。点时间线正文可阅读，再点正文即可原地编辑。正文随文字增加自然展开。点照片可看大图，编辑时移除照片可撤销。
- 编辑器显示「草稿已存本机」后，本次改动已写入设备。退出编辑时也会保存草稿。新建的草稿从右下角「继续草稿」打开，修改已有备忘的草稿从时间线上标有「有草稿」的卡片打开。
- 长按时间线里的备忘正文或编辑器中的正文，可选中部分文字并复制。
- 备忘、照片和草稿保存在应用私有空间。清除应用数据或卸载会清除这些记录。

## 开发与发布

界面由 Vue、TypeScript 和 Vite 构建。Capacitor 提供本机 WebView，Android 壳处理系统照片选择、桌面快捷项与返回键。IndexedDB 事务管理备忘、分类、照片及草稿。APK 内包含完整前端，可离线启动。

先用 Node.js 22 或 24 安装锁定依赖，再构建前端。

~~~sh
npm --prefix web ci
npm --prefix web run build
~~~

Android 构建使用 JDK 21、Android SDK 36、build-tools 36.0.0 及已缓存的 Gradle 依赖。

~~~sh
python3 scripts/build-android.py --lint
python3 scripts/archive-source.py shijian-v1.3.0
~~~

新工作树可复用同级 home-inventory 的本机工具链与签名输入。也可用 --toolchain 和 --signing-dir 指定对应目录。签名目录中的 release.p12 和 password.txt 只在本机构建时读取。用 --debug 构建调试包进行 WebView 检查。

用 python3 test/browser.py 在 WSL 的本机 Windows Chrome 上测试生产构建。当地日期可运行 TZ=Asia/Shanghai node test/calendar-dates.mjs 与 TZ=America/New_York node test/calendar-dates.mjs 核对。该命令使用临时浏览器档案和合成数据。版本记录和接续说明分别见 [开发历史](docs/DEVELOPMENT-HISTORY.md) 和 [开发上下文](docs/AI-CONTEXT.md)。

### 安卓实机安装与故障排查

从时笺仓库根目录运行下列命令。构建和回归通过后先确认 APK 的签名与上一版相同。使用已知手机连接进行覆盖安装，应用 ID 为 `app.shijian.memo`。

```sh
shijian_adb=.release/windows-adb/platform-tools/adb.exe
"$shijian_adb" -P 5047 start-server
"$shijian_adb" -P 5047 server-status
"$shijian_adb" -P 5047 -d shell getprop ro.product.marketname
"$shijian_adb" -P 5047 -d shell dumpsys package app.shijian.memo | rg 'versionName=|versionCode='
shijian_version=$(node -p "require('./web/package.json').version")
shijian_apk="$PWD/dist/v$shijian_version/时笺-Android-v$shijian_version.apk"
"$shijian_adb" -P 5047 -d install --streaming -r "$(wslpath -w "$shijian_apk")"
"$shijian_adb" -P 5047 -d shell dumpsys package app.shijian.memo | rg 'versionName=|versionCode='
```

- Windows 看得到 K80 而默认 ADB 为空时，先核对 `server-status` 中的操作系统。默认 5037 可能连到 WSL 的 Linux 服务。实机用 Windows ADB 独立端口 5047，解锁后可用「文件传输」和系统调试授权接入。WSL 的本地端口或 Windows 互操作受限时，按宿主流程授权对应命令。
- 中文 APK 路径在 Windows ADB 非流式安装时可能被错误映射到 `/data/local/tmp/./.`。使用 `wslpath -w` 和上例的流式覆盖安装。
- K80 若拒绝脚本触摸并报 `INJECT_EVENTS`，使用手动触摸及只读窗口检查。旧模拟器触摸没有响应时，先查看前台是否被系统无响应弹窗遮挡。
- K80 长按出现「文本识别」时，查看 `dumpsys window` 中浮层的包名。本机已复现 `com.miui.contentextension` 的 `TaplusSplashFloatView`，由小米「传送门」独立显示。该设置页有「应用黑名单」，可由用户只加入「时笺」。应用里的选字规则仍负责正文和普通控件。
- 月底运行日历回归时，「明天」可能在下个月。由当天通过右方向键跨月后选择目标日期，避免测试直接查找尚未进入的日期单元格。

项目采用 [MIT License](LICENSE)，安装包内附第三方组件许可。
