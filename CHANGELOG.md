# 更新日志

本文件记录网易云音乐工具箱（Netease_url 修改版）的版本更新。项目版本号以根目录 `VERSION` 为唯一来源，当前为 `2.2.1`；发布新版本时同步更新 `VERSION`、本文件、`README.md` 和 `docs/使用文档.md`。

> 说明：`2.0.0` 及之前的历史条目为 2026-12-30 根据 Git 提交记录、README、使用文档和界面截图整理补记，日期为大致归档时间，不代表精确的发布时间。

## [2.2.1] - 2027-01-01

### 变更

- 组件来源：按 `uiverse-io/galaxy`（MIT）挑选 4 个组件，复制交互结构与动效思路后改写为项目 `tokens.css` 令牌与四套皮肤配色，不直接套用原始样式：
  - `Buttons/0x-Sarthak_hungry-penguin-30.html`（CTA 箭头 + 右侧扩散底块）→ 5 个表单主按钮（搜索 / 解析 / 解析歌单 / 解析专辑 / 下载音乐）：新增 `btn-cta`、`btn-label` 与内联箭头 SVG；扩散层静置隐藏、悬停/键盘聚焦时从右侧扩散铺满；原 0.8s/2s 动画缩短为 0.3s/0.25s；极光蓝悬停底色较亮，扩散层通过 `--accent-sheen: rgba(255,255,255,0.06)` 降到 6%，保证白字对比度仍 ≥ 4.5:1。
  - `Inputs/Alien14k_honest-goat-49.html`（`:placeholder-shown` 浮动标签）→ 歌曲搜索关键词、返回数量、歌曲 ID / 歌单 ID / 专辑 ID / 音乐 ID 共 6 个输入框：标签在输入框内部上浮，不切边框；静置用 `--placeholder`、上浮用 `--label-2`、聚焦用 `--accent-text`，四套皮肤对比度均 ≥ 4.5:1；数字输入隐藏浏览器上下箭头。
  - `Toggle-switches/AbanoubMagdy1_pink-panda-32.html`（带回弹的弹簧旋钮）→「强制刷新」开关：旋钮位移改用 `--ease-spring: cubic-bezier(0.34, 1.56, 0.64, 1)`，按住时旋钮拉宽；颜色、焦点环与 44px 点击区仍按项目令牌与 HIG。
  - `loaders/AHMED-MIT_curly-rabbit-4.html`（同心双环加载器）→ 登录页二维码占位 `.spinner`（外圈浅灰 + 内圈反向强调色）与按钮忙碌态 `.btn-spinner`（16px 双环）；浅底按钮的 spinner 跟随文字颜色；减少动态时停止旋转并保留文字状态。
- `index.js` / `login.js` 的按钮忙碌态改为保存并还原按钮原始 HTML，忙碌时显示 spinner + 进行中文案，避免覆盖主按钮箭头；`index.js` 的「下载音乐」也复用 `setBusy`。
- 新增 `static/favicon.svg`（品牌红底 ♪ 圆角图标），主页、登录页、网页访问验证页统一用 `url_for('static', filename='favicon.svg')` 引用，消除控制台 `favicon.ico` 404。
- `THIRD_PARTY_NOTICES.md` 增加 `uiverse-io/galaxy` 组件改写来源与 MIT 许可说明；`tests/test_routes.py` 增加 `favicon.svg` 链接与可访问性断言。
- `VERSION` 递增至 `2.2.1`。

### 文档

- 同步更新 `README.md`、`docs/使用文档.md`、`docs/修改说明.txt`、`THIRD_PARTY_NOTICES.md`；`docs/screenshots/` 六张界面截图按新组件与浮动标签界面重新截取。

## [2.2.0] - 2027-01-01

### 变更

- 引入共享设计令牌 `static/css/tokens.css`：主页、登录页、访问验证页共用一套语义变量（四套皮肤颜色、字体、字号、圆角、动效），去掉三处重复的主题变量定义。
- 按 Apple HIG 收敛视觉层次：液态玻璃只保留在顶栏功能层（皮肤栏、登录入口、功能分段导航、返回链接），内容卡片、列表、歌词框、登录卡片改为实色标准材质，去掉背景模糊、发光投影、渐变按钮与霓虹配色。
- 四套皮肤主按钮改为实色强调色；占位符、次文字、链接、错误/成功/警告/VIP 状态色全部按 WCAG 4.5:1 重新计算；新增 `prefers-contrast: more` 高对比度配色。
- 无障碍：全站键盘 `:focus-visible` 焦点环；触屏设备可点控件最小 44px；最小字号提高到 12px；功能页签与登录方式补全 `role="tab"`、`aria-selected`、`aria-controls`，皮肤按钮、账号卡与「本次登录保存到」补 `aria-pressed`；「我的歌单」列表项与账号卡支持键盘 Enter / 空格操作。
- 系统偏好：`theme-init.js` 首次访问跟随 `prefers-color-scheme`（浅色→浅色清爽，深色→深色网易红），有 `localStorage` 记录时仍以用户选择为准；新增 `prefers-reduced-motion`、`prefers-reduced-transparency` 支持，开启时关闭动画并停用 Glass-HQ、玻璃表面回退为实色。
- 交互反馈：搜索、单曲 / 歌单 / 专辑解析、音乐下载、批量下载的 `alert()` 校验与结果提示改为表单下方行内状态（`role="status"`、`aria-live="polite"`），请求期间按钮禁用并显示「搜索中… / 解析中…」等文案；首次进入显示空状态引导。
- 界面细节：顶栏与内容列统一 920px 对齐；功能页签改为玻璃分段控件（去掉选中态底块 + 红色短下划线的双重信号）；单曲解析结果由六色徽标改为「标签—值」信息行；列表行内「解析」为强调文字按钮、「下载」为浅色填充（tinted）按钮，每屏只保留一个主按钮；缓存说明精简为一行，「强制刷新」改为系统风格开关（仍沿用原 `#force-refresh` 复选框，接口参数不变）；移动端功能页签改为 3×2 网格、首页皮肤栏折叠为圆点；登录页标题去除 Cookie 文件路径等技术细节；访问验证页改用共享令牌并支持已保存皮肤。
- 路由测试补充 `tokens.css` 链接与可访问性断言。
- `VERSION` 递增至 `2.2.0`。

### 文档

- 同步更新 `README.md`、`docs/使用文档.md`、`docs/修改说明.txt` 中的版本号与界面说明。

## [2.1.4] - 2026-12-30

### 变更

- 统一模板静态资源路径：`templates/index.html` 与 `templates/login.html` 中原有的 `../static/...` 相对路径全部改为 `url_for('static', filename=...)`，覆盖 Bootstrap、jQuery、APlayer 与 Glass-HQ 样式/脚本，避免后续增加二级路径页面时资源失效。
- 路由测试增加断言，确保模板不再包含 `../static/` 相对路径且静态资源地址仍可访问。
- `VERSION` 递增至 `2.1.4`。

### 文档

- 同步更新 `README.md`、`docs/使用文档.md`、`docs/修改说明.txt` 中的当前版本号与模板静态资源说明。

## [2.1.3] - 2026-12-30

### 变更

- 模板拆分：`templates/index.html` 的 CSS/JS 拆分到 `static/css/index.css`、`static/js/index.js`，`templates/login.html` 拆分到 `static/css/login.css`、`static/js/login.js`；主题初始化脚本统一为 `static/js/theme-init.js`，模板保留 `url_for('static', ...)`、Jinja 网页访问判断和页脚版本号。
- `/health` 加入网页访问保护白名单：开启 `WEB_ACCESS_ENABLED` 时未验证也可访问 `/health`，`/api/*` 与页面仍需验证；`/static/` 保持公开。
- 审计全部 81 处 `except Exception`：重点路径和缓存、下载、登录、接口层共 45 处改为 `logger.exception`，另有 23 处通过 `warning/debug(..., exc_info=True)` 或 `logging.getLogger(...).exception` 保留 traceback；其余 13 处为连接/回滚/文件清理等预期静默分支或带 `from exc` 重新抛出，避免业务校验噪声和过度日志。
- 新增自动化测试：`tests/test_routes.py`（模板拆分、静态资源、`/health` 白名单、网页访问登录流程、参数校验、搜索/缓存路由与 30 条路由注册）、`tests/test_music_downloader.py`（本地 HTTP 下载、内存下载、HTTP 失败、进度查询与异常日志、UTF-8 文件名截断）、`tests/test_http_session.py`（连接复用与不保存响应 Cookie）；连同原有 `tests/test_cache_store.py` 共 19 项测试通过。
- `VERSION` 递增至 `2.1.3`。

### 文档

- 同步更新 `README.md`、`docs/使用文档.md`、`docs/修改说明.txt` 中的版本号、目录结构、测试入口与网页访问保护说明。

## [2.1.2] - 2026-12-30

### 变更

- 将 `backend/main.py` 拆分为应用入口 + `backend/services.py` + `backend/blueprints/`（`pages` / `login` / `music` / `download` / `cache`）五个 Blueprint，原有 30 条路由路径与请求方法保持不变。
- 新增 `backend/http_session.py` 统一创建带连接池且不保存响应 Cookie 的 Session；下载音频、封面、缓存图片、短链检查、我的歌单和网易云 API 请求统一复用连接池。
- 批量下载 worker、下载器、缓存清理和主要接口入口改用 `logger.exception` 记录 traceback，对外错误响应格式保持不变。
- 新增 `tests/test_cache_store.py`（pytest + 临时 SQLite），覆盖 TTL 过期、超量 LRU 清理到约 90%、`refresh=True` 绕过缓存和账号槽位缓存隔离。
- `VERSION` 递增至 `2.1.2`。

### 修复

- 清理 `backend/main.py` 文件头注释中误粘贴的个人面板地址，恢复为纯 `音乐搜索` 说明。

### 文档

- 同步更新 `README.md`、`docs/使用文档.md`、`docs/修改说明.txt` 中的目录结构、版本号与本次优化说明。

## [2.1.1] - 2026-12-30

### 变更

- `backend/music_api.py` 新增模块级 `requests.Session` + `HTTPAdapter(pool_connections=8, pool_maxsize=16)`，并将歌词、搜索、歌单、专辑、账号信息、VIP 查询等网易云请求统一接入连接复用；Session 不保存响应 Cookie，Cookie 仍按请求显式传入，避免主/子账号串 Cookie。
- `scripts/start.sh` 改为条件安装：`ffmpeg` 已存在时跳过 `apk add`，关键 Python 依赖可正常 import 时跳过 `pip install`，仅在缺失时安装；`docker/Dockerfile` 同步为 `scripts/start.sh` 增加执行权限。
- `backend/main.py` 与 `backend/music_downloader.py` 统一使用新增的 `backend/file_utils.py` 生成安全文件名：过滤非法字符并按 UTF-8 字节截断，保留扩展名和 `[quality]` 后缀。
- `requirements.txt` 移除后端未直接使用的 `colorama`。
- `VERSION` 递增至 `2.1.1`。

### 修复

- 修复 `_read_app_version()` 在 `VERSION` 缺失或为空时回退为硬编码 `2.0.0` 的问题，现回退为 `unknown` 并输出警告日志。
- 修复超长中文或 emoji 歌名超过文件系统 255 字节限制导致 `/download` 保存失败或 ffmpeg 写元数据失败的问题；文件名上限预留 `.tagging` 临时文件所需字节（最终名称上限 247 字节）。

### 文档

- 同步更新 `README.md`、`docs/使用文档.md`、`docs/修改说明.txt` 中的版本号、目录结构与启动脚本说明。

## [2.1.0] - 2026-12-30

从 `Music_url` 同步纯网易云部分与缓存优化能力，不引入 QQ 音乐相关代码、接口或界面。

### 新增

- 新增 `backend/cache_store.py` 数据库缓存层：默认 SQLite（`cache/cache.db`），配置完整的 `CACHE_MYSQL_HOST`、`CACHE_MYSQL_USER`、`CACHE_MYSQL_PASSWORD`、`CACHE_MYSQL_DATABASE` 后自动切换 MySQL；`requirements.txt` 补充 `pymysql`。
- 新增 `/api/image-cache` 图片缓存代理：网易云头像/封面首次下载后写入数据库，之后直接返回；头像缓存 7 天、封面缓存 30 天，平台图片失效时优先返回旧缓存兜底；单张上限 20MB、仅允许网易云图片域名、不接受 SVG。
- 新增 `/api/cache/stats` 缓存统计接口：返回当前缓存后端、SQLite 路径或 MySQL 信息、图片/API 缓存占用与最近清理结果。
- 图片缓存总容量默认上限 **1GB（`IMAGE_CACHE_MAX_MB=1024`）**，接口结果缓存默认上限 **512MB（`API_CACHE_MAX_MB=512`）**；支持启动清理、写入后检查及后台定时清理（默认每 600 秒），过期记录删除，超量按最久未使用清理到约 90%；SQLite 删除后执行 `incremental_vacuum`。
- 搜索、单曲解析信息/歌词、歌单解析、专辑解析、我的歌单、音乐下载信息接入接口缓存：歌曲搜索 10 分钟、单曲信息/歌词 24 小时、播放与下载直链 2 分钟、歌单 30 分钟、专辑 6 小时、我的歌单 5 分钟；按当前生效账号槽位 + Cookie 文件修改时间 + 参数隔离，避免主/子账号串缓存。
- 页面返回值中的网易云图片地址统一改写为站内 `/api/image-cache` 地址；响应头 `X-Music-Cache` 与 `X-Image-Cache` 显示缓存状态（`HIT` / `MISS` / `REFRESH` / `STALE`）。
- 首页顶部新增缓存提示与「强制刷新（忽略缓存）」开关，勾选后搜索、解析、下载请求带 `refresh=1` 绕过缓存；「我的歌单」点击「刷新同步」同样强制绕过缓存。
- 切换歌曲搜索 / 单曲解析 / 歌单解析 / 专辑解析页签时保留各功能上次结果，只显示当前功能对应的结果区域；从「我的歌单」点击歌单时仍显示下方歌单结果。
- 主页、账号登录页、网页访问验证页页脚统一显示 `v{{ app_version }}` 版本号。

### 变更

- `/health`、`/api/info` 与三个页面版本号统一读取根目录 `VERSION`，当前版本号递增为 `2.1.0`。
- `docker/docker-compose.yml` 增加 `../cache:/app/cache` 持久化卷，并补充 `CACHE_*`、`IMAGE_CACHE_MAX_MB`、`API_CACHE_MAX_MB` 等环境变量示例与说明。
- `.gitignore`、`.dockerignore` 排除 `cache/`；`docker/Dockerfile` 补充 `VERSION` 随构建上下文进入镜像及缓存依赖说明。
- 登录页移除重复的 `<title>` 标签，保留「账号登录 - 网易云音乐工具箱」。

### 修复

- 修复 `/api/netease/my/playlists?refresh=1` 未生效的问题：`_is_refresh_request` 现在兼容 `request.args` 等 MultiDict，不再只识别普通 dict。
- 图片缓存 key 纳入 `avatar` / `cover` 类型，避免同一 URL 被不同用途复用时 TTL 混用；并发下载锁改用弱引用容器，避免长期运行累积大量锁对象。
- `/download` 文件下载路径改为 `api_service.get_download_dir('netease') / filename`，与单曲实际保存目录 `downloads/netease/` 保持一致。
- 前端下载出错时解析后端返回的 JSON Blob，显示具体错误信息而不是统一提示。

### 文档

- 同步更新 `README.md`、`docs/使用文档.md`：补充缓存机制、强制刷新、切页保留结果、版本页脚、缓存环境变量表、新增 API 与常见问题。

## [2.0.0] - 2026-12-30

### 新增

- 账号体系升级为 **1 个主账号 + 最多 5 个子账号**：主账号 `cookie.txt`，子账号 `accounts/cookie_sub_1.txt` ~ `accounts/cookie_sub_5.txt`；旧版 `accounts/cookie_sub.txt` 启动时自动兼容迁移到子账号 1，并保留旧文件。
- 登录页支持「+ 添加子账号（x/5）」和「本次登录保存到 main / sub1~sub5」，账号卡片展示昵称、VIP 标签、VIP 剩余/过期天数、Cookie 文件和「生效中」标记，可分别清除。
- 新增「我的歌单」只读同步页签：展示我喜欢的音乐、我创建的歌单、我收藏的歌单；自动读取当前生效账号头像并处理 HTTPS、防外链失败回退；点击歌单加载全部曲目。
- 歌单曲目自动分页：默认每页 20 条，可选 20 / 50 / 100 / 200 / 500 条或自定义 1–2000 条；「一键下载歌单」始终下载整张歌单。
- 新增网页访问保护（Docker 默认开启）：`/web-login` 输入访问密码，验证后保持 7 天会话，默认密码 `netease-url`。
- 顶栏接入 MIT 协议的 `@glass-hq/liquid-glass`：支持 WebGL2 的浏览器启用真实折射液态玻璃，不支持时自动回退 CSS 毛玻璃；切换皮肤后重新绘制玻璃。
- 新增根目录 `VERSION` 与 `CHANGELOG.md`，`/health` 和 `/api/info` 的版本号统一从 `VERSION` 读取。

### 变更

- 首页顶栏变为可突破 900px 内容区（最高 1160px），「已登录 / 退出访问 / 皮肤切换」与品牌位于同一顶行，窄屏保持紧凑并可换行。
- 登录页页签顺序调整为「二维码扫码 → Cookie 导入 → 手机验证码」，二维码扫码默认激活。
- 二维码改为按需显示：所选账号已登录时展示「账号有效，无需扫码」，不展示二维码也不请求/轮询；点击「仍要扫码登录其他账号 / 刷新二维码」才展开。
- 四套主题统一液态玻璃变量，品牌 Logo 增加高光质感；皮肤按钮保留红色高光玻璃胶囊，当前页签保留红色短下划线。

### 修复

- 修复账号有效时登录页仍自动请求二维码的问题，并清理在途请求与轮询定时器。
- 修复旧版单子账号 Cookie 文件无法直接沿用的问题。

### 文档

- 同步更新 `README.md`、`docs/使用文档.md`、`THIRD_PARTY_NOTICES.md`，以及四套主题、登录页、网页访问保护截图。
- 补充 `docs/screenshots/` 中所有主题与登录页预览图。

## [1.2.0] - 2026-12-29（历史整理）

### 新增

- 主账号 / 子账号双槽位：主账号 `cookie.txt`，子账号 `accounts/cookie_sub.txt`，支持选择本次登录保存到主账号或子账号。
- 账号信息升级：显示昵称、VIP 标签、VIP 还有几天到期 / 已过期几天及到期日期；主账号无 VIP 时自动改用有 VIP 的子账号，都无 VIP 时继续用主账号并提示。
- 顶栏液态玻璃风格：半透明毛玻璃、顶部高光、内侧折射高光与悬浮阴影，四套主题分别适配。
- 新增 `docs/screenshots/login.png` 登录页截图。

### 变更

- 首页顶栏合并为单行布局；登录页二维码扫码页签置顶并默认激活。
- 优化深色 / 浅色 / 黑胶复古 / 极光蓝四套主题下的按钮与标签栏视觉。

### 修复

- 修复底栏未固定页面底部、歌单长标题导致换行和按钮堆叠等界面问题。

## [1.1.0] - 2026-12-28（历史整理）

### 新增

- 新增第四套「极光蓝」主题皮肤与对应 README 预览截图。
- 登录页增加双账号卡片、二维码 / Cookie / 手机验证码三种登录方式说明与界面优化。

### 变更

- 统一四套主题的变量、卡片圆角、按钮与 APlayer 播放器配色。
- 补充 Docker Compose、目录挂载、访问保护配置说明。

### 文档

- 更新 `README.md`、`docs/使用文档.md` 及 `docs/screenshots/theme-*.png`、`docs/screenshots/login.png`。

## [1.0.0] - 2026-12-28（历史整理）

### 新增

- 基于 [Suxiaoqinx/Netease_url](https://github.com/Suxiaoqinx/Netease_url) 修改的个人版基线：歌曲搜索、单曲解析、歌单解析、专辑解析、音乐下载。
- 网页登录：二维码扫码、手机验证码、Cookie 导入；Cookie 写入项目根目录 `cookie.txt`。
- 歌单后台批量下载：创建任务、查询进度、取消任务；3 线程并发，单首失败自动重试 1 次，同一时间只运行一个任务，关闭页面任务继续。
- 多主题皮肤：深色网易红（默认）、浅色清爽、黑胶复古，主题选择保存在浏览器 `localStorage`。
- 顶部横向功能标签栏：歌曲搜索 / 单曲解析 / 歌单解析 / 专辑解析 / 音乐下载。
- 前端依赖本地化：Bootstrap、jQuery、APlayer 放入 `static/`，不依赖外网 CDN。
- Docker 部署文件、入口脚本与 ffmpeg 音频元数据写入支持。

### 变更

- 功能选择由下拉框改为顶部横向标签栏，原 `#mode-select` 隐藏保留，搜索和列表跳转逻辑保持兼容。
- 下载文件统一保存到 `downloads/netease/`，同名文件自动跳过。