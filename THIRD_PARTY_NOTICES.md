# 第三方库许可说明

本项目 `static/` 目录随仓库分发了以下开源前端库，均采用 MIT License，版权归各自作者所有：

| 文件 | 项目 | 版本 | 许可 | 版权 |
|---|---|---|---|---|
| `static/bootstrap.min.css`、`static/bootstrap.bundle.min.js` | Bootstrap | 5.1.3 | MIT License | Copyright (c) 2011-2021 The Bootstrap Authors |
| `static/jquery.min.js` | jQuery | 3.7.1 | MIT License | Copyright OpenJS Foundation and other contributors |
| `static/APlayer.min.css`、`static/APlayer.min.js` | APlayer | 1.10.1 | MIT License | Copyright (c) DIYgod |
| `static/vendor/glass-hq/*` | Glass HQ Liquid Glass（`@glass-hq/liquid-glass`） | 0.1.3 | MIT License | Copyright (c) 2026 Glass HQ |

## 组件写法参考（未分发原文件）

以下界面组件的交互结构与动效写法参考了 `uiverse-io/galaxy`（<https://github.com/uiverse-io/galaxy>，MIT License，Copyright (c) 2024 Uiverse）。仓库没有分发其原始文件，仅在 `static/css/tokens.css`、`static/css/index.css`、`static/css/login.css` 中以项目设计令牌重写了对应样式：

| 组件 | galaxy 源文件 | 项目内的改写产物 |
| --- | --- | --- |
| CTA 箭头 + 扩散底块按钮 | `Buttons/0x-Sarthak_hungry-penguin-30.html` | `index.css` 的 `.btn-cta` / `.btn-arrow` |
| 浮动标签输入框 | `Inputs/Alien14k_honest-goat-49.html` | `index.css` 的 `.field-float` / `.field-label` |
| 弹簧旋钮开关 | `Toggle-switches/AbanoubMagdy1_pink-panda-32.html` | `index.css` 的 `.switch-track::after` 弹簧曲线 |
| 同心双环加载器 | `loaders/AHMED-MIT_curly-rabbit-4.html` | `login.css` 的 `.spinner`、`tokens.css` 的 `.btn-spinner` |

## MIT License 通用条款

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.