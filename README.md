# 网易云音乐工具箱（Netease_url 修改版）

基于 [Suxiaoqinx/Netease_url](https://github.com/Suxiaoqinx/Netease_url)（MIT License）修改的个人自用版本，仅供学习交流，请勿用于商业用途或侵犯音乐版权。

纯网易云音乐单音源：支持歌曲搜索、单曲解析、歌单解析、专辑解析、音乐下载，并包含**网页登录（扫码 / 手机验证码 / Cookie 导入）**、**1 个主账号 + 最多 5 个子账号 VIP 自动切换**、**「我的歌单」只读同步与自动头像**、**歌单曲目分页**、**歌单后台批量下载**、**多主题皮肤**、**顶部功能标签栏**、**液态玻璃顶栏**和**数据库缓存（默认 SQLite，可切换 MySQL）**。

当前版本：**v2.2.1**

[使用文档](./docs/使用文档.md) · [更新日志](./CHANGELOG.md) · [修改说明](./docs/修改说明.txt)

## 界面预览

| 深色网易红（默认） | 浅色清爽 | 黑胶复古 | 极光蓝 |
| --- | --- | --- | --- |
| ![深色网易红](docs/screenshots/theme-dark.png) | ![浅色清爽](docs/screenshots/theme-light.png) | ![黑胶复古](docs/screenshots/theme-vinyl.png) | ![极光蓝](docs/screenshots/theme-aurora.png) |

### 登录页与访问保护

![登录页](docs/screenshots/login.png)

![网页访问保护](docs/screenshots/web-login.png)

## 当前功能一览

### 浏览器界面

- **顶部功能标签栏**：歌曲搜索 / 单曲解析 / 歌单解析 / 专辑解析 / 音乐下载 / **我的歌单**，采用玻璃分段控件，当前选中项以填充底色和加粗文字标示（宽屏一行、窄屏 3×2 网格）。
- **四套主题皮肤**：深色网易红（默认）、浅色清爽、黑胶复古、极光蓝；首次访问跟随系统浅色 / 深色偏好，手动选择后保存在浏览器 `localStorage`（键名 `netease_theme`）；窄屏皮肤栏折叠为圆点。
- **顶栏液态玻璃**：玻璃只用于顶栏功能层（皮肤栏、登录入口、功能分段导航、返回链接），内容卡片与列表为实色标准材质；接入 MIT 协议的 `@glass-hq/liquid-glass`（位于 `static/vendor/glass-hq/`），支持 WebGL2 的浏览器显示真实折射液态玻璃，不支持时回退为 CSS 毛玻璃，开启「减少动态 / 减少透明度」时不启用折射并回退实色。
- **可访问性与系统偏好**：所有配色按 WCAG 4.5:1 校验，提供键盘焦点环、触屏 44px 点击目标、最小 12px 字号，支持 `prefers-reduced-motion`、`prefers-reduced-transparency`、`prefers-contrast: more`。
- **前端依赖本地化**：Bootstrap、jQuery、APlayer 放入 `static/` 本地加载，不依赖外网 CDN；三页共用 `static/css/tokens.css` 设计令牌；新增 `static/favicon.svg` 品牌图标。
- **组件微交互（改写自 uiverse-io/galaxy，MIT）**：6 个主输入框为浮动标签（静置在框内，聚焦/有值时上浮）；5 个表单主按钮带箭头与悬停扩散底块（0.3s / 0.25s 短动效）；「强制刷新」为带回弹的弹簧旋钮；二维码占位与按钮忙碌态使用同心双环加载器，忙碌时按钮显示 spinner + 进行中文案并在结束后还原箭头。原始片段均改写为项目令牌，`THIRD_PARTY_NOTICES.md` 记录来源。
- **缓存状态提示**：主页面顶部显示一行缓存提示与「强制刷新」开关（默认关闭，开启后本次搜索 / 解析 / 下载忽略缓存）；切换歌曲搜索 / 单曲解析 / 歌单解析 / 专辑解析页签后保留上一次结果。
- **页面版本号**：主页、账号登录页和网页访问验证页页脚统一显示当前 `VERSION` 版本号。

### 账号体系（网易云音乐）

- **1 个主账号 + 最多 5 个子账号**：主账号 `cookie.txt`，子账号 `accounts/cookie_sub_1.txt` ~ `accounts/cookie_sub_5.txt`；旧版 `accounts/cookie_sub.txt` 启动时自动兼容迁移到子账号1（保留旧文件）。
- **登录页**：显示账号卡片、「+ 添加子账号（x/5）」和「本次登录保存到」；账号卡片展示昵称、VIP 标签、VIP 剩余/过期天数、对应 Cookie 文件和「生效中」标记，可分别清除。
- **三种登录方式**：二维码扫码、手机验证码、Cookie 导入（自动识别完整 Cookie / 仅 `MUSIC_U`）。
- **二维码按需显示**：所选账号已登录时显示「账号有效，无需扫码」，不展示二维码；二维码过期、登录失败、清除账号，或点击「仍要扫码登录其他账号 / 刷新二维码」时才显示或刷新二维码。
- **VIP 自动切换**：主账号没有 VIP 时自动切换到有 VIP 的子账号；主、子账号都没有 VIP 时继续使用主账号，并在登录页提示高音质可能不可用。

### 我的歌单（只读同步）

- 第 6 个功能页签「我的歌单」：进入页签优先读取 5 分钟缓存；点击「刷新同步」会强制绕过缓存重新拉取当前生效账号的歌单，不会修改平台上的点赞/收藏。
- 分组展示：**我喜欢的音乐**、**我创建的歌单**、**我收藏的歌单**。
- **自动头像**：标题左侧圆形头像自动读取当前生效账号头像，图片通过站内 `/api/image-cache` 缓存；加载失败时回退为昵称首字或「♪」。
- 点击任意歌单即可加载其全部曲目到歌单解析结果卡片，可播放、单曲下载或一键下载整张歌单。

### 歌单解析、分页与下载

- **单曲 / 歌单 / 专辑解析**：支持输入网易云 ID 或网易云链接。
- **歌单曲目自动分页**：默认每页 **20 条**；每页条数可选 **20 / 50 / 100 / 200 / 500 条**，或选「自定义」在 **1–2000** 之间任意设置；分页栏提供上一页 / 下一页 / 当前页码与总数。
- **一键下载歌单**：下载的是**整张歌单**而不是当前页；例如歌单有 1000 首，即使每页设为 20 条，也会全部下载。后台 3 线程并发，单首失败自动重试 1 次，支持进度轮询、成功/失败计数、失败列表和取消任务；同一时间只运行一个批量任务，关闭页面任务仍继续。
- **音乐下载**：单曲下载后用 ffmpeg 写入标题、歌手、专辑、封面等元数据（未安装 ffmpeg 时跳过元数据写入）。
- **下载目录**：单曲下载与整张歌单批量下载统一保存到 `downloads/netease/`；文件名为 `歌手 - 歌名.ext`，同名文件已存在时跳过；超长歌名按 UTF-8 字节截断（最终文件名不超过 247 字节，保留扩展名与音质后缀）。

### 缓存（默认 SQLite，可切换 MySQL）

- **存储后端**：默认使用 SQLite，数据库文件为 `cache/cache.db`，重启服务/Docker 容器后仍保留；在环境变量中配置完整的 `CACHE_MYSQL_HOST`、`CACHE_MYSQL_USER`、`CACHE_MYSQL_PASSWORD`、`CACHE_MYSQL_DATABASE` 后会自动切换到 MySQL，无需修改代码。也可用 `CACHE_BACKEND=sqlite|mysql` 强制指定。
- **头像与封面图片缓存**：我的头像、歌单封面、专辑封面、歌曲封面统一通过站内 `/api/image-cache` 接口读取，首次下载后保存到缓存数据库的 `image_cache` 表，之后直接从数据库返回；头像缓存 7 天，封面缓存 30 天，平台图片失效时优先用旧缓存兜底。单张图片最大 20MB，仅允许网易云图片域名，不接受 SVG。图片缓存默认总容量上限 **1GB（`IMAGE_CACHE_MAX_MB=1024`）**。
- **接口结果缓存**：保存到 `api_cache` 表，按当前生效账号槽位 + Cookie 文件修改时间 + 参数区分，避免主/子账号串缓存：
  - 歌曲搜索：10 分钟
  - 单曲解析信息/歌词：24 小时；播放/下载直链只缓存 2 分钟，避免直链过期
  - 歌单解析：30 分钟
  - 专辑解析：6 小时
  - 我的歌单：5 分钟，点击「刷新同步」强制绕过缓存
  - 音乐下载：复用歌曲信息缓存与已下载音频文件
- **自动清理**：服务启动时清理一次；读取时发现过期按未命中处理并回源，回源失败优先返回旧缓存；写入后及后台每 10 分钟（`CACHE_CLEANUP_INTERVAL_SEC=600`）清理过期记录，并在总大小超过上限时按最后访问时间删除最久未使用记录到约 90%。SQLite 删除后执行 `incremental_vacuum`；MySQL 删除后空间可复用，可定期执行 `OPTIMIZE TABLE image_cache, api_cache;` 回收表空间。
- **前端保留结果**：切换歌曲搜索 / 单曲解析 / 歌单解析 / 专辑解析页签后，切回时会保留并显示上一次结果；页面顶部「强制刷新（忽略缓存）」勾选后本次操作直接向平台获取最新数据。
- 接口响应头 `X-Music-Cache` 会显示缓存状态（`HIT` / `MISS` / `REFRESH` / `STALE`），`/api/cache/stats` 可查看当前缓存后端（`sqlite`/`mysql`）、图片/API 缓存占用与最近清理时间；`X-Image-Cache` 显示图片缓存状态。
- 缓存目录 `cache/` 已加入 `.gitignore` 与 `.dockerignore`；SQLite 模式通过 Docker 卷 `../cache:/app/cache` 持久化，MySQL 模式数据保存在 MySQL 中。

### 网页访问保护（仅 Docker 默认开启）

- Docker 镜像默认 `WEB_ACCESS_ENABLED=1`，首次访问页面或 API 会跳转到 `/web-login` 输入访问密码，验证后保持 7 天登录状态；默认密码 `netease-url`，建议通过 `WEB_ACCESS_PASSWORD` 修改。
- 本地直接运行 `python backend/main.py` 默认不开启访问保护。

## 目录结构

```text
Netease_url/
├── backend/
│   ├── main.py             # Flask 入口：应用创建、访问保护、请求钩子与 Blueprint 注册
│   ├── services.py         # 共享配置、API 服务、账号状态与缓存辅助函数
│   ├── http_session.py     # 共享连接池 Session（不保存响应 Cookie）
│   ├── blueprints/
│   │   ├── pages.py        # 首页与登录页
│   │   ├── login.py        # 网页访问验证与网易云登录接口
│   │   ├── cache.py        # 图片缓存与缓存统计接口
│   │   ├── music.py        # 健康检查、歌曲/搜索/歌单/专辑/我的歌单/API 信息
│   │   └── download.py     # 单曲下载与歌单批量下载任务
│   ├── cache_store.py      # 数据库缓存：默认 SQLite / 可选 MySQL，图片（上限 1GB）与接口结果缓存、自动清理
│   ├── music_api.py        # 网易云 API、头像/VIP 查询、扫码登录、Cookie 读取
│   ├── music_downloader.py # 音乐下载与 ffmpeg 元数据写入
│   ├── file_utils.py       # 文件名非法字符清理与 UTF-8 字节长度截断
│   └── qr_login.py         # 命令行版二维码登录工具
├── tests/
│   ├── conftest.py
│   ├── test_cache_store.py     # 缓存 TTL、LRU、refresh 与账号隔离测试
│   ├── test_routes.py          # 模板拆分、/health 白名单、路由校验与登录保护测试
│   ├── test_music_downloader.py # 下载器本地 HTTP 下载、进度与异常日志测试
│   └── test_http_session.py    # 连接复用与不保存响应 Cookie 测试
├── templates/
│   ├── index.html          # 主页（六页签、我的歌单、分页、液态玻璃顶栏）
│   ├── login.html          # 网易云登录页（1 主 + 最多 5 子账号、液态玻璃顶栏）
│   └── web_login.html      # 网页访问保护页（仅 Docker 默认启用）
├── static/                 # 本地前端资源
│   ├── css/                # 设计令牌（tokens.css）与主页/登录页样式（index.css / login.css）
│   ├── js/                 # 从模板拆分出的脚本（index.js / login.js / theme-init.js）
│   ├── vendor/glass-hq/    # Glass-HQ 液态玻璃依赖
│   └── *.min.*             # Bootstrap / jQuery / APlayer 本地依赖
├── docker/
│   ├── Dockerfile
│   └── docker-compose.yml  # 完整部署配置（端口 5005，容器名 netease-url）
├── scripts/
│   ├── entrypoint.sh       # Docker 容器入口脚本（LF 换行）
│   └── start.sh            # 条件安装 ffmpeg/依赖并启动服务（已存在则跳过安装）
├── docs/
│   ├── screenshots/        # 界面预览截图
│   ├── 使用文档.md         # 详细使用与 API 文档
│   └── 修改说明.txt        # 修改记录
├── accounts/               # 子账号 Cookie 目录（运行时生成，已忽略）
│                           # 内含 cookie_sub_1.txt ~ cookie_sub_5.txt
├── downloads/              # 下载根目录（运行时生成，已忽略）
│   └── netease/            # 网易云单曲与歌单批量下载文件
├── cache/                  # 缓存目录（运行时生成，已忽略）
│   └── cache.db            # SQLite 缓存数据库：image_cache / api_cache 表（WAL 模式可能带 -wal/-shm 文件）
├── logs/                   # 运行日志目录（运行时生成，已忽略）
├── .dockerignore           # 排除 .git/.venv/accounts/downloads/cache/.env 等，避免打进镜像
├── .env                    # 命令行入口环境变量（LEVEL / MODE / URL）
├── .gitignore
├── requirements.txt        # 网易云、Web 与 MySQL 缓存（pymysql）依赖
├── cookie.txt.example      # 网易云主账号 Cookie 示例
├── LICENSE                 # MIT License（Copyright (c) 2024 Suxiaoqinx）
├── THIRD_PARTY_NOTICES.md  # 第三方库许可说明
├── VERSION                 # 唯一版本号来源（当前 2.2.1）
├── CHANGELOG.md            # 版本更新日志
└── README.md
```

## 版本管理

- 项目根目录 `VERSION` 是唯一版本号来源，当前版本为 **`2.2.1`**。
- 后端启动时读取 `VERSION`：`/health` 与 `/api/info` 的 `version` 字段返回该值，主页、账号登录页、网页访问验证页页脚统一显示当前版本号（如 `v2.2.1`）；`VERSION` 缺失或为空时回退为 `unknown` 并输出警告日志。
- 后续每次更新至少递增修订号（`2.2.1 → 2.2.2`）；新增较大功能递增次版本号（`2.2.x → 2.3.0`）；不兼容改动递增主版本号（`2.x.x → 3.0.0`）。
- Docker 构建时 `VERSION` 随 `COPY . .` 复制到容器 `/app/VERSION`，容器内与本地读取同一份版本号，无需在 Docker 配置中重复填写。
- 每次更新递增 `VERSION` 的同时，必须在 [`CHANGELOG.md`](./CHANGELOG.md) 顶部新增对应版本的更新日志，记录该版本新增、变更与修复内容。

## 测试

```bash
# 建议在独立虚拟环境执行，避免污染运行环境
pip install -r requirements.txt pytest
pytest tests -q
```

当前测试覆盖缓存层、路由与网页访问保护、下载器、HTTP 连接复用；测试不访问真实网易云接口。

## 快速开始

### 环境要求

- Python 3.10+（推荐 Python 3.12，与 Docker 镜像一致）
- 网易云音乐黑胶会员账号（获取高音质资源需要会员权限；不登录也可搜索和查看部分信息）
- ffmpeg（用于下载后写入音频元数据；未安装时跳过元数据写入，不影响下载）

### 安装步骤

#### 1. 克隆项目

```bash
git clone https://github.com/zhoujiuci/Netease_url.git
cd Netease_url
```

#### 2. 安装依赖

```bash
pip install -r requirements.txt
```

#### 3. 配置账号（任选，也可启动后在网页登录）

- 主账号：复制 `cookie.txt.example` 为 `cookie.txt`，填入网易云 Cookie：

```text
MUSIC_U=你的MUSIC_U值; os=pc; appver=8.9.75;
```

- 也可以启动服务后打开 `http://localhost:5000/login`，在账号区域点击卡片或「本次登录保存到」选择 **主账号 / 子账号1~5**，再扫码、验证码或导入 Cookie，成功后自动写入对应文件，无需重启。
- 子账号文件为 `accounts/cookie_sub_1.txt` ~ `accounts/cookie_sub_5.txt`；旧版 `accounts/cookie_sub.txt` 会自动迁移到子账号1。
- `cookie.txt`、`accounts/`、`downloads/`、`cache/`、`logs/` 均已加入 `.gitignore`，请勿把凭证提交到 GitHub。

#### 4. 启动服务

```bash
python backend/main.py
```

> 需要从项目根目录运行（IDEA 中把运行脚本设为 `backend/main.py`，工作目录保持项目根目录）。

#### 5. 访问界面

- 主页：`http://localhost:5000`
- 登录页：`http://localhost:5000/login`

## Docker 部署

### 完整部署示例

`docker/docker-compose.yml` 已是完整可用的部署配置（与仓库文件一致）：

```yaml
services:
  netease-url:
    build:
      context: ..
      dockerfile: docker/Dockerfile
    container_name: netease-url
    env_file:
      - ../.env
    ports:
      - "5005:5000"
    volumes:
      - ../cookie.txt:/app/cookie.txt
      - ../accounts:/app/accounts
      - ../downloads:/app/downloads
      - ../cache:/app/cache
    environment:
      - WEB_ACCESS_ENABLED=1
      # 建议按需取消下面这行注释并改成自己的密码
      # - WEB_ACCESS_PASSWORD=你的访问密码
      # 可选：固定会话密钥，重启容器后仍保持 7 天访问状态
      # - WEB_SECRET_KEY=请替换成一串随机字符串
      # 可选：缓存上限与缓存后端（默认 SQLite，配置完整 MySQL 后自动切换）
      # - IMAGE_CACHE_MAX_MB=1024
      # - API_CACHE_MAX_MB=512
      # - CACHE_BACKEND=auto
      # - CACHE_MYSQL_HOST=192.168.1.10
      # - CACHE_MYSQL_PORT=3306
      # - CACHE_MYSQL_USER=music_cache
      # - CACHE_MYSQL_PASSWORD=你的密码
      # - CACHE_MYSQL_DATABASE=netease_url_cache
      # - CACHE_MYSQL_FALLBACK_SQLITE=1
      # - CACHE_CLEANUP_INTERVAL_SEC=600
    restart: unless-stopped
```

在项目根目录执行：

```bash
# 首次启动前必须先创建 cookie.txt，否则 Docker 可能把挂载点建成目录
cp cookie.txt.example cookie.txt

# 构建并启动（修改代码、模板或 Dockerfile 后需要重新构建镜像）
docker compose -f docker/docker-compose.yml up -d --build
```

- 启动后访问 `http://localhost:5005`，首次会进入 `/web-login`，默认访问密码为 `netease-url`（建议设置 `WEB_ACCESS_PASSWORD`）。
- 容器名为 `netease-url`，宿主机端口 `5005:5000`。
- 下载文件保存在容器 `/app/downloads/netease`，对应宿主机挂载目录下 `downloads/netease/`。
- 缓存默认保存在容器 `/app/cache/cache.db`（SQLite），对应宿主机 `cache/cache.db`：图片缓存默认上限 1GB，接口结果缓存默认上限 512MB；过期与超量缓存由启动清理、写入后检查及后台每 10 分钟定时清理。配置 MySQL 环境变量后缓存改存 MySQL，已有的旧 SQLite 数据库与旧版 `cache/images/`、`cache/api/` 文件均保留不删除。
- 容器启动日志会打印当前缓存后端（`SQLite (...)` 或 `MySQL (...)`）；MySQL 配置不完整时继续使用 SQLite，配置完整但连接失败时默认回退 SQLite 并在日志输出警告。
- 根目录 `.dockerignore` 已排除 `.git`、`.idea`、`.venv`、`__pycache__`、`.env`、`cookie.txt`、`accounts/`、`downloads/`、`cache/`、`logs/` 等，不会把本地凭证、缓存和环境打进镜像；凭证、下载目录与缓存通过挂载卷在运行时注入。

挂载默认使用相对路径（相对于 `docker/` 目录）：

- `../cookie.txt:/app/cookie.txt`：主账号 Cookie 文件，首次启动前把 `cookie.txt.example` 复制为 `cookie.txt`
- `../accounts:/app/accounts`：子账号 Cookie 目录，保存 `cookie_sub_1.txt` ~ `cookie_sub_5.txt`，会自动创建
- `../downloads:/app/downloads`：下载根目录，内部自动创建 `netease/`，会自动创建
- `../cache:/app/cache`：缓存目录，默认 SQLite 数据库为 `/app/cache/cache.db`，保存 `image_cache` 与 `api_cache` 表（图片默认上限 1GB），会自动创建；配置 MySQL 后已有的 SQLite 数据库和旧版 `cache/images`、`cache/api` 保留不删除

如果要把 Cookie、账号、下载或缓存目录放到 NAS 等其他位置，只需修改 `volumes` 冒号左侧的宿主机路径，右侧容器内路径保持不变，例如：

```yaml
volumes:
  - /vol1/1000/Docker/netease-url/cookie.txt:/app/cookie.txt
  - /vol1/1000/Docker/netease-url/accounts:/app/accounts
  - /vol1/1000/Docker/netease-url/downloads:/app/downloads
  - /vol1/1000/Docker/netease-url/cache:/app/cache
```

### 环境变量说明

| 变量 | 默认值 | 说明 |
|---|---|---|
| `WEB_ACCESS_ENABLED` | Docker 下为 `1` | 是否开启网页访问保护：`1/true/yes/on` 开启，`0/false` 关闭。开启后首次访问会跳转到 `/web-login`；本地直接运行 `python backend/main.py` 默认不开启 |
| `WEB_ACCESS_PASSWORD` | `netease-url` | 网页访问密码，建议修改为自己的密码。只要设置此变量就会自动开启访问保护；可在 `docker/docker-compose.yml` 的 `environment` 或 NAS 容器环境变量中配置 |
| `WEB_SECRET_KEY` | 每次启动随机生成 | Flask 会话签名密钥，可选。不设置时容器重启后浏览器需要重新输入访问密码；设置固定随机字符串后可保持 7 天内的访问状态 |
| `LEVEL` | `lossless` | 来自 `.env`，传给 `scripts/entrypoint.sh` 的 `--level` 参数；当前 Web 模式仅保留传递，不影响网页下载 |
| `MODE` | `api` | 来自 `.env`，传给 `scripts/entrypoint.sh` 的 `--mode` 参数；当前 Web 模式仅保留传递 |
| `URL` | `http://127.0.0.1:5000` | 来自 `.env`，传给 `scripts/entrypoint.sh` 的 `--url` 参数；当前 Web 模式仅保留传递 |
| `TZ` | `Asia/Shanghai` | 容器时区，已在 `docker/Dockerfile` 中设置，一般无需修改 |
| `MUSIC_CACHE_DIR` | `<项目根>/cache` | 仅 SQLite 缓存使用的缓存根目录，数据库文件为其中的 `cache.db` |
| `CACHE_BACKEND` | `auto` | 缓存后端：`auto` 自动选择（默认 SQLite，配置完整 MySQL 后使用 MySQL）；`sqlite` 强制 SQLite；`mysql` 强制 MySQL（缺少 MySQL 配置会启动失败） |
| `CACHE_MYSQL_HOST` | 空 | MySQL 地址；与 USER / PASSWORD / DATABASE 四项齐全后自动启用 MySQL |
| `CACHE_MYSQL_PORT` | `3306` | MySQL 端口 |
| `CACHE_MYSQL_USER` | 空 | MySQL 用户名 |
| `CACHE_MYSQL_PASSWORD` | 空 | MySQL 密码 |
| `CACHE_MYSQL_DATABASE` | 空 | MySQL 数据库名（需提前创建，字符集 `utf8mb4`；表由程序自动创建） |
| `CACHE_MYSQL_FALLBACK_SQLITE` | `1` | MySQL 配置完整但连接失败时是否回退 SQLite；`0` 表示直接启动失败 |
| `CACHE_CLEANUP_INTERVAL_SEC` | `600` | 后台定时清理过期/超量缓存的间隔（秒）；启动时也会清理一次，`0` 关闭后台定时清理 |
| `IMAGE_CACHE_MAX_MB` | `1024` | 图片缓存总容量上限（MB），默认 1024 即 1GB，超出后按最久未使用自动清理到约 90% |
| `API_CACHE_MAX_MB` | `512` | 接口 JSON 结果缓存总容量上限（MB），默认 512，超出后按最久未使用清理 |

> Docker 镜像基于 `python:3.12-alpine`，已安装 `ffmpeg` 并安装 `requirements.txt`（含 MySQL 缓存依赖 `pymysql`）。本项目为纯网易云单音源，不依赖 QQ 音乐相关包，Alpine 基础镜像可正常构建。

## Web 界面使用

1. 右上角点击「登录」进入登录页（`/login`）：默认显示 **二维码扫码** 页签，可切换 **Cookie 导入 / 手机验证码**；账号区支持 1 个主账号 + 最多 5 个子账号，可点击卡片或「本次登录保存到」选择槽位。所选账号已登录时二维码区显示「账号有效，无需扫码」；二维码过期、登录失败、清除账号或点击「仍要扫码登录其他账号 / 刷新二维码」才显示或刷新二维码。主账号无 VIP 时自动改用有 VIP 的子账号；已登录时首页右上角显示绿色圆点「已登录 · 账号槽位」。
2. 顶部标签栏切换功能：**歌曲搜索 / 单曲解析 / 歌单解析 / 专辑解析 / 音乐下载 / 我的歌单**。
3. 右上角皮肤栏切换主题：**深色网易红（默认）/ 浅色清爽 / 黑胶复古 / 极光蓝**（窄屏折叠为四个圆点）。
4. 歌单解析：输入歌单 ID 或歌单链接 → 点击「解析歌单」→ 曲目按每页 20 条分页展示，可在分页栏切换 20/50/100/200/500 条或自定义 1–2000 条；右上角选择音质 → 点击「一键下载歌单」下载整张歌单（不受当前页限制），可查看进度条、成功/失败计数和失败列表，并随时取消。
5. 「我的歌单」：进入页签优先读取 5 分钟缓存，或点击「刷新同步」强制只读同步当前生效账号的「我喜欢的音乐 / 我创建的歌单 / 我收藏的歌单」，标题左侧显示账号头像（经站内图片缓存）；点击歌单加载全部曲目，可播放、单曲下载或一键下载整张歌单。
6. 单曲/专辑列表中的「解析」「下载」按钮会自动跳转到对应标签页。
7. 页面顶部提示「已启用缓存」，右侧为「强制刷新」开关；开启后本次搜索、解析或下载会绕过缓存直接回源（默认 SQLite 缓存，配置 MySQL 后自动切换，图片缓存上限 1GB）；切换搜索/解析页签会保留上次结果。
8. 主页、登录页和网页访问验证页页脚显示当前版本号（读取根目录 `VERSION`）。

各功能详细步骤、接口参数和返回示例见 [docs/使用文档.md](./docs/使用文档.md)。

## API 接口

服务默认监听 `0.0.0.0:5000`，通用响应格式：

```json
{
  "status": 200,
  "success": true,
  "message": "success",
  "data": {}
}
```

| 接口 | 方法 | 说明 |
|---|---|---|
| `/health` | GET | 健康检查，返回 Cookie 状态、下载根目录与版本号 |
| `/search` | GET / POST | 搜索歌曲（`keyword`/`keywords`/`q`，`limit`） |
| `/song` | GET / POST | 解析单曲（`id`/`url`，`level`，`type`=url/name/lyric/json） |
| `/playlist` | GET / POST | 解析歌单（`id`） |
| `/playlist/download` | POST | 创建歌单批量下载任务（`id` 或 `url`、`quality`、可选 `limit`；不传 `limit` 即整张歌单） |
| `/playlist/download/status` | GET | 查询批量任务进度（`task_id`） |
| `/playlist/download/cancel` | POST | 取消批量任务（`task_id`） |
| `/album` | GET / POST | 解析专辑（`id`） |
| `/download` | GET / POST | 下载单曲文件或返回 JSON（`id`、`quality`、`format`=file/json） |
| `/api/accounts/status` | GET | 查询主账号 / 子账号1~5 的登录状态、VIP 状态、当前生效账号与 `sub_count`/`can_add_sub`（`?refresh=1` 强制刷新） |
| `/api/login/status` | GET | 查询当前生效账号的登录状态（兼容旧接口） |
| `/api/netease/my/playlists` | GET | 只读同步当前生效账号资料、头像及「我喜欢的音乐 / 我创建的歌单 / 我收藏的歌单」（`?refresh=1` 绕过缓存） |
| `/api/image-cache` | GET | 头像/封面图片缓存代理（`url`、`source`、`kind`=avatar/cover），首次下载写入缓存数据库，后续直接返回 |
| `/api/cache/stats` | GET | 查看缓存后端（`backend` 为 `sqlite` 或 `mysql`）、图片/API 缓存占用（图片默认上限 1GB）与最近清理结果 |
| `/api/login/qr` | GET / POST | 生成网易云扫码登录二维码 |
| `/api/login/qr/status` | GET | 轮询扫码状态，成功后写入 `slot` 对应账号（默认主账号） |
| `/api/login/cookie` | POST | 手动导入 Cookie（完整 Cookie / 仅 MUSIC_U），JSON 可带 `slot`=`main` / `sub1`~`sub5` |
| `/api/login/captcha/sent` | POST | 发送手机登录短信验证码（同手机号 60 秒限一次） |
| `/api/login/cellphone` | POST | 手机号 + 短信验证码登录，JSON 可带 `slot`=`main` / `sub1`~`sub5` |
| `/api/login/logout` | POST | 清除指定账号的登录 Cookie，JSON `{ "slot": "main" }` 或 `{ "slot": "sub1" }`~`sub5` |
| `/api/info` | GET | 服务信息、版本号（读取根目录 `VERSION`）、支持的音质与实际下载目录 |

详细请求/响应示例及错误码见 [docs/使用文档.md](./docs/使用文档.md)。

## 注意事项

- 必须使用黑胶会员账号的 Cookie 才能解析高音质资源，Cookie 失效后可在 `/login` 重新登录（扫码、手机验证码或导入 Cookie）。主账号无 VIP 时会自动使用有 VIP 的子账号；所有已登录账号都没有 VIP 时仍使用主账号，高音质解析可能失败。
- 网页登录成功后会覆盖当前所选账号的 Cookie：主账号覆盖项目根目录的 `cookie.txt`，子账号覆盖 `accounts/cookie_sub_1.txt` ~ `cookie_sub_5.txt`；兼容传入 `slot=sub` 时按子账号1处理。
- 歌单曲目默认每页 20 条，可切换 20/50/100/200/500 或自定义 1–2000；「一键下载歌单」始终下载整张歌单，不受当前页或每页条数限制。
- 批量下载与单曲下载统一保存到 `downloads/netease/`；同名文件（`歌手 - 歌名.ext`）已存在会直接跳过；超长中文或 emoji 文件名按 UTF-8 字节截断，避免超过文件系统 255 字节限制。
- 前端通过 Flask `url_for('static', filename=...)` 加载样式脚本；直接双击打开 `templates/index.html` 只能查看未渲染模板，搜索/解析/下载需要后端服务运行。
- 服务默认无登录鉴权，请勿直接暴露到公网；Docker 默认开启网页访问保护，建议设置 `WEB_ACCESS_PASSWORD`。
- 本项目仅供个人学习与技术交流使用，音乐版权归网易云音乐及版权方所有，请勿用于商业用途或传播侵权内容。

## License 与致谢

- 本项目基于 [Suxiaoqinx/Netease_url](https://github.com/Suxiaoqinx/Netease_url) 修改，原项目采用 MIT License，Copyright (c) 2024 Suxiaoqinx，见 [LICENSE](./LICENSE)。
- 原项目作者另有独立开发的线上体验站（闭源），不属于本仓库 MIT 代码范围。
- 前端依赖 Bootstrap、jQuery、APlayer、Glass HQ Liquid Glass（`@glass-hq/liquid-glass`）均为 MIT License，详见 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。
- 感谢原作者 [Suxiaoqinx](https://github.com/Suxiaoqinx) 及 [Ravizhan](https://github.com/ravizhan)。
