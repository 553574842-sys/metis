# Metis 介绍网站

用浏览器打开本目录的 `index.html` 即可预览。也可以在本目录运行以下命令，然后访问 [http://127.0.0.1:4173/](http://127.0.0.1:4173/)。

```powershell
python -m http.server 4173 --bind 127.0.0.1
```

页面使用静态 HTML、CSS 和 JavaScript。右上角可切换中英文，英文地址也可通过 `?lang=en` 直接打开。交互示例的三个问题、回答和引用均为虚构预设。

- `index.html` 包含页面结构和中英文文案，`styles.css` 定义布局及视觉样式，`site.js` 管理语言切换和交互示例。
- `assets/metis.svg` 来自项目的 `frontend/src/metis.svg`。`assets/metis-40.mp4` 沿用现有 40 秒无声演示，`demo-poster.webp` 取自视频画面。首屏截图来自独立运行的 Windows 预览版，只含随包附带的 Mock 演示资料。
- Windows 预览版和安装方式以 [GitHub 发布页](https://github.com/553574842-sys/metis/releases/tag/v0.1.0-preview)及[项目说明](https://github.com/553574842-sys/metis)为准。开发版抖音收藏同步的权限与配置见项目中的 `docs/douyin-cli.md`。
- 许可说明依据 [Metis Source License 1.0](https://github.com/553574842-sys/metis/blob/main/LICENSE)及[简体中文译文](https://github.com/553574842-sys/metis/blob/main/LICENSE.zh-CN.md)。
