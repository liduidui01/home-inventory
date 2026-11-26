# 时笺

用时间线回看文字和照片，按自己的场景分类。时笺是 Android 8.0 及以上的本机备忘录。

- 打开应用点右下角「新建」，输入文字或选照片，再点「保存」。支持的桌面可长按时笺图标，点「新建备忘」直达编辑器。
- 点左上角打开分类，选择分类后，新备忘会预选该分类。用「管理分类」新建、改名或换色，删除分类时该分类的备忘会归到「未分类」。
- 点右上角搜索当前分类的正文。点时间线正文可编辑，点照片可看大图。退出编辑时会保存本次草稿，再次打开可继续。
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
python3 scripts/archive-source.py shijian-v1.0.0
~~~

新工作树可复用同级 home-inventory 的本机工具链与签名输入。也可用 --toolchain 和 --signing-dir 指定对应目录。签名目录中的 release.p12 和 password.txt 只在本机构建时读取。用 --debug 构建调试包进行 WebView 检查。

用 python3 test/browser.py 在 WSL 的本机 Windows Chrome 上测试生产构建。该命令使用临时浏览器档案和合成数据。版本记录和接续说明分别见 [开发历史](docs/DEVELOPMENT-HISTORY.md) 和 [开发上下文](docs/AI-CONTEXT.md)。

项目采用 [MIT License](LICENSE)，安装包内附第三方组件许可。
