# 时笺

用时间线回看文字和照片，按自己的场景分类。时笺是 Android 8.0 及以上的本机备忘录。

- 打开应用点右下角「新建」，输入文字或选照片，再点「保存」。支持的桌面可长按时笺图标，点「新建备忘」直达编辑器。
- 点左上角打开分类，选择分类后，新备忘会预选该分类。用「管理分类」新建、改名或换色，删除分类时该分类的备忘会归到「未分类」。
- 在底栏「我的」打开日历回看某一天。有备忘的日期会标点。日期、分类与搜索可以一起使用，清除后会回到原阅读位置。
- 点右上角搜索当前范围的正文，搜索框内可以清除搜索词。点时间线正文可阅读，进入后再点正文即可原地编辑。正文随文字增加自然展开。退出编辑时会保存本次草稿，再次打开可继续。点照片可看大图，编辑时移除照片可撤销。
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
python3 scripts/archive-source.py shijian-v1.1.2
~~~

新工作树可复用同级 home-inventory 的本机工具链与签名输入。也可用 --toolchain 和 --signing-dir 指定对应目录。签名目录中的 release.p12 和 password.txt 只在本机构建时读取。用 --debug 构建调试包进行 WebView 检查。

用 python3 test/browser.py 在 WSL 的本机 Windows Chrome 上测试生产构建。当地日期可运行 TZ=Asia/Shanghai node test/calendar-dates.mjs 与 TZ=America/New_York node test/calendar-dates.mjs 核对。该命令使用临时浏览器档案和合成数据。版本记录和接续说明分别见 [开发历史](docs/DEVELOPMENT-HISTORY.md) 和 [开发上下文](docs/AI-CONTEXT.md)。

项目采用 [MIT License](LICENSE)，安装包内附第三方组件许可。
