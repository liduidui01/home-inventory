# 发布产物目录

2026-11-16按用户最新要求清理后，家中物品只保留v1.8.0及之后的交付版本。安装包、源码、说明和校验文件按版本集中存放，独立AI技能ZIP不再随版交付。

```text
dist/
  README.md
  v1.8.0/
  v1.8.1/
  v1.8.2/
  v1.9.0/
  v1.9.1/                  当前应用版本
  legacy-grocy/
    v2.17.1/home-inventory-cn_2.17.1_x64.msi
    v2.17.2/home-inventory-cn_2.17.2_x64.msi
```

## 当前下载入口

- [Windows安装包](../dist/v1.9.1/家中物品-安装包-Windows-x64-v1.9.1.msi)
- [安卓APK](../dist/v1.9.1/android-arm64v8.apk)
- [源码](../dist/v1.9.1/家中物品-源码-v1.9.1.zip)
- [校验清单](../dist/v1.9.1/SHA256SUMS-v1.9.1.txt)

## 旧Grocy的实际位置

这两个包仍然存在，不在家中物品版本目录里：

- [Grocy 2.17.1安装包](../dist/legacy-grocy/v2.17.1/home-inventory-cn_2.17.1_x64.msi)
- [Grocy 2.17.2安装包](../dist/legacy-grocy/v2.17.2/home-inventory-cn_2.17.2_x64.msi)

完整路径前缀为 `/home/babori/for_home/home-inventory/dist/legacy-grocy/`。`dist`是本机忽略目录，Git／源码包中不包含这些安装包，上述链接需要访问本机交付目录。

## 技能包与构建

Windows、安卓构建直接输出到 `dist/v版本号/`。同版源码、指南、使用说明、验证记录和校验文件也在该目录。

应用内AI直接使用的技能源码保留。独立下载ZIP不是体验内置AI所必需，常规构建不再自动运行 `scripts/package-ai-skill.py`，也不单独复制技能ZIP到dist；确需在外部工具使用时再手动生成。已发布安装包和源码包内部原有资源不改写，本次只删除dist中独立交付的技能ZIP及其独立校验文件。

在对应版本目录执行 `sha256sum -c SHA256SUMS-v版本号.txt`。总清单已移除被删除的技能ZIP项，其余文件散列不变。保留的源码包仍对应原发布标签；本次清理不重建安装包或移动标签。

## 清理范围与接续

本次按用户明确要求删除10个v1.8.0之前版本目录、`dist/backups/`中的个人备份，以及独立技能ZIP／校验文件，共61个文件，释放约1.33GiB。没有为删除的备份创建恢复副本；应用实际数据库、签名材料、备忘和Git历史保留。剩余45条校验记录通过。

先前整理的路径映射记录在本机 `.release/dist-organization-20261116.json`；本次删除范围、释放大小和保留文件校验记录在 `.release/dist-retention-20261116.json`，均不包含备份内容。旧版本记录中的平铺路径是历史位置；保留版本现在按 `dist/v版本号/原文件名` 查找，已删除交付包不再提供下载。

这属于交付清理与构建步骤维护，应用版本不变，未重跑应用功能测试。后续清理其他数据仍需对应的用户要求。
