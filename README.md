# 网易云音乐工具箱（Netease_url 修改版）

基于 [Suxiaoqinx/Netease_url](https://github.com/Suxiaoqinx/Netease_url)（MIT License）修改的个人自用版本，仅供学习交流，请勿用于商业用途或侵犯音乐版权。

纯网易云音乐单音源：支持歌曲搜索、单曲解析、歌单解析、专辑解析、音乐下载，并包含**网页登录（扫码 / 手机验证码 / Cookie 导入）**、**1 个主账号 + 最多 5 个子账号 VIP 自动切换**、**「我的歌单」只读同步与自动头像**、**歌单曲目分页**、**歌单后台批量下载**、**多主题皮肤**、**顶部功能标签栏**和**液态玻璃顶栏**。

[使用文档](./docs/使用文档.md) · [修改说明](./docs/修改说明.txt)

## 界面预览

| 深色网易红（默认） | 浅色清爽 | 黑胶复古 | 极光蓝 |
| --- | --- | --- | --- |
| ![深色网易红](docs/screenshots/theme-dark.png) | ![浅色清爽](docs/screenshots/theme-light.png) | ![黑胶复古](docs/screenshots/theme-vinyl.png) | ![极光蓝](docs/screenshots/theme-aurora.png) |

### 登录页与访问保护

![登录页](docs/screenshots/login.png)

![网页访问保护](docs/screenshots/web-login.png)

## 当前功能一览

### 浏览器界面

- **顶部功能标签栏**：歌曲搜索 / 单曲解析 / 歌单解析 / 专辑解析 / 音乐下载 / **我的歌单**，当前选中项高亮。
- **四套主题皮肤**：深色网易红（默认）、浅色清爽、黑胶复古、极光蓝；皮肤栏位置固定，选择保存在浏览器 `localStorage`（键名 `netease_theme`）。
- **顶栏液态玻璃**：首页与登录页顶栏统一宽度，接入 MIT 协议的 `@glass-hq/liquid-glass`（位于 `static/vendor/glass-hq/`），支持 WebGL2 的浏览器显示真实折射液态玻璃，不支持时回退为 CSS 毛玻璃。
- **前端依赖本地化**：Bootstrap、jQuery、APlayer 放入 `static/` 本地加载，不依赖外网 CDN。

### 账号体系（网易云音乐）

- **1 个主账号 + 最多 5 个子账号**：主账号 `cookie.txt`，子账号 `accounts/cookie_sub_1.txt` ~ `accounts/cookie_sub_5.txt`；旧版 `accounts/cookie_sub.txt` 启动时自动兼容迁移到子账号1（保留旧文件）。
- **登录页**：显示账号卡片、「+ 添加子账号（x/5）」和「本次登录保存到」；账号卡片展示昵称、VIP 标签、VIP 剩余/过期天数、对应 Cookie 文件和「生效中」标记，可分别清除。
- **三种登录方式**：二维码扫码、手机验证码、Cookie 导入（自动识别完整 Cookie / 仅 `MUSIC_U`）。
- **二维码按需显示**：所选账号已登录时显示「账号有效，无需扫码」，不展示二维码；二维码过期、登录失败、清除账号，或点击「仍要扫码登录其他账号 / 刷新二维码」时才显示或刷新二维码。
- **VIP 自动切换**：主账号没有 VIP 时自动切换到有 VIP 的子账号；主、子账号都没有 VIP 时继续使用主账号，并在登录页提示高音质可能不可用。

### 我的歌单（只读同步）

- 第 6 个功能页签「我的歌单」：进入页签或点击「刷新同步」会调用只读接口重新拉取当前生效账号的歌单，不会修改平台上的点赞/收藏。
- 分组展示：**我喜欢的音乐**、**我创建的歌单**、**我收藏的歌单**。
- **自动头像**：标题左侧圆形头像自动读取当前生效账号头像，自动升级为 HTTPS 并使用 `referrerpolicy="no-referrer"`，加载失败时回退为昵称首字或「♪」。
- 点击任意歌单即可加载其全部曲目到歌单解析结果卡片，可播放、单曲下载或一键下载整张歌单。

### 歌单解析、分页与下载

- **单曲 / 歌单 / 专辑解析**：支持输入网易云 ID 或网易云链接。
- **歌单曲目自动分页**：默认每页 **20 条**；每页条数可选 **20 / 50 / 100 / 200 / 500 条**，或选「自定义」在 **1–2000** 之间任意设置；分页栏提供上一页 / 下一页 / 当前页码与总数。
- **一键下载歌单**：下载的是**整张歌单**而不是当前页；例如歌单有 1000 首，即使每页设为 20 条，也会全部下载。后台 3 线程并发，单首失败自动重试 1 次，支持进度轮询、成功/失败计数、失败列表和取消任务；同一时间只运行一个批量任务，关闭页面任务仍继续。
- **音乐下载**：单曲下载后用 ffmpeg 写入标题、歌手、专辑、封面等元数据（未安装 ffmpeg 时跳过元数据写入）。
- **下载目录**：单曲下载与整张歌单批量下载统一保存到 `downloads/netease/`；文件名为 `歌手 - 歌名.ext`，同名文件已存在时跳过。

### 网页访问保护（仅 Docker 默认开启）

- Docker 镜像默认 `WEB_ACCESS_ENABLED=1`，首次访问页面或 API 会跳转到 `/web-login` 输入访问密码，验证后保持 7 天登录状态；默认密码 `netease-url`，建议通过 `WEB_ACCESS_PASSWORD` 修改。
- 本地直接运行 `python backend/main.py` 默认不开启访问保护。

## 目录结构

```text
Netease_url/
├── backend/
│   ├── main.py             # Flask 主程序：路由、多子账号、我的歌单、歌单批量下载、访问保护
│   ├── music_api.py        # 网易云 API、头像/VIP 查询、扫码登录、Cookie 读取
│   ├── music_downloader.py # 音乐下载与 ffmpeg 元数据写入
│   └── qr_login.py         # 命令行版二维码登录工具
├── templates/
│   ├── index.html          # 主页（六页签、我的歌单、分页、液态玻璃顶栏）
│   ├── login.html          # 网易云登录页（1 主 + 最多 5 子账号、液态玻璃顶栏）
│   └── web_login.html      # 网页访问保护页（仅 Docker 默认启用）
├── static/                 # 本地前端依赖（Bootstrap / jQuery / APlayer / Glass-HQ）
├── docker/
│   ├── Dockerfile
│   └── docker-compose.yml  # 完整部署配置（端口 5005，容器名 netease-url）
├── scripts/
│   ├── entrypoint.sh       # Docker 容器入口脚本（LF 换行）
│   └── start.sh            # 安装依赖并启动服务脚本
├── docs/
│   ├── screenshots/        # 界面预览截图
│   ├── 使用文档.md         # 详细使用与 API 文档
│   └── 修改说明.txt        # 修改记录
├── accounts/               # 子账号 Cookie 目录（运行时生成，已忽略）
│                           # 内含 cookie_sub_1.txt ~ cookie_sub_5.txt
├── downloads/              # 下载根目录（运行时生成，已忽略）
│   └── netease/            # 网易云单曲与歌单批量下载文件
├── logs/                   # 运行日志目录（运行时生成，已忽略）
├── .dockerignore           # 排除 .git/.venv/accounts/downloads/.env 等，避免打进镜像
├── .env                    # 命令行入口环境变量（LEVEL / MODE / URL）
├── .gitignore
├── requirements.txt
├── cookie.txt.example      # 网易云主账号 Cookie 示例
├── LICENSE                 # MIT License（Copyright (c) 2024 Suxiaoqinx）
├── THIRD_PARTY_NOTICES.md  # 第三方库许可说明
└── README.md
```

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
- `cookie.txt`、`accounts/`、`downloads/`、`logs/` 均已加入 `.gitignore`，请勿把凭证提交到 GitHub。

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
    environment:
      - WEB_ACCESS_ENABLED=1
      # 建议按需取消下面这行注释并改成自己的密码
      # - WEB_ACCESS_PASSWORD=你的访问密码
      # 可选：固定会话密钥，重启容器后仍保持 7 天访问状态
      # - WEB_SECRET_KEY=请替换成一串随机字符串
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
- 根目录 `.dockerignore` 已排除 `.git`、`.idea`、`.venv`、`__pycache__`、`.env`、`cookie.txt`、`accounts/`、`downloads/`、`logs/` 等，不会把本地凭证和环境打进镜像；凭证与下载目录通过挂载卷在运行时注入。

挂载默认使用相对路径（相对于 `docker/` 目录）：

- `../cookie.txt:/app/cookie.txt`：主账号 Cookie 文件，首次启动前把 `cookie.txt.example` 复制为 `cookie.txt`
- `../accounts:/app/accounts`：子账号 Cookie 目录，保存 `cookie_sub_1.txt` ~ `cookie_sub_5.txt`，会自动创建
- `../downloads:/app/downloads`：下载根目录，内部自动创建 `netease/`，会自动创建

如果要把 Cookie、账号或下载目录放到 NAS 等其他位置，只需修改 `volumes` 冒号左侧的宿主机路径，右侧容器内路径保持不变，例如：

```yaml
volumes:
  - /vol1/1000/Docker/netease-url/cookie.txt:/app/cookie.txt
  - /vol1/1000/Docker/netease-url/accounts:/app/accounts
  - /vol1/1000/Docker/netease-url/downloads:/app/downloads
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

> Docker 镜像基于 `python:3.12-alpine`，已安装 `ffmpeg` 并安装 `requirements.txt`。本项目为纯网易云单音源，不依赖 QQ 音乐相关包，Alpine 基础镜像可正常构建。

## Web 界面使用

1. 右上角点击「登录」进入登录页（`/login`）：默认显示 **二维码扫码** 页签，可切换 **Cookie 导入 / 手机验证码**；账号区支持 1 个主账号 + 最多 5 个子账号，可点击卡片或「本次登录保存到」选择槽位。所选账号已登录时二维码区显示「账号有效，无需扫码」；二维码过期、登录失败、清除账号或点击「仍要扫码登录其他账号 / 刷新二维码」才显示或刷新二维码。主账号无 VIP 时自动改用有 VIP 的子账号；已登录时首页右上角显示绿色圆点「已登录 · 账号槽位」。
2. 顶部标签栏切换功能：**歌曲搜索 / 单曲解析 / 歌单解析 / 专辑解析 / 音乐下载 / 我的歌单**。
3. 右上角「皮肤」栏切换主题：**深色网易红（默认）/ 浅色清爽 / 黑胶复古 / 极光蓝**。
4. 歌单解析：输入歌单 ID 或歌单链接 → 点击「解析歌单」→ 曲目按每页 20 条分页展示，可在分页栏切换 20/50/100/200/500 条或自定义 1–2000 条；右上角选择音质 → 点击「一键下载歌单」下载整张歌单（不受当前页限制），可查看进度条、成功/失败计数和失败列表，并随时取消。
5. 「我的歌单」：进入页签或点击「刷新同步」只读同步当前生效账号的「我喜欢的音乐 / 我创建的歌单 / 我收藏的歌单」，标题左侧显示账号头像；点击歌单加载全部曲目，可播放、单曲下载或一键下载整张歌单。
6. 单曲/专辑列表中的「解析」「下载」按钮会自动跳转到对应标签页。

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
| `/health` | GET | 健康检查，返回 Cookie 状态与下载根目录 |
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
| `/api/netease/my/playlists` | GET | 只读同步当前生效账号资料、头像及「我喜欢的音乐 / 我创建的歌单 / 我收藏的歌单」 |
| `/api/login/qr` | GET / POST | 生成网易云扫码登录二维码 |
| `/api/login/qr/status` | GET | 轮询扫码状态，成功后写入 `slot` 对应账号（默认主账号） |
| `/api/login/cookie` | POST | 手动导入 Cookie（完整 Cookie / 仅 MUSIC_U），JSON 可带 `slot`=`main` / `sub1`~`sub5` |
| `/api/login/captcha/sent` | POST | 发送手机登录短信验证码（同手机号 60 秒限一次） |
| `/api/login/cellphone` | POST | 手机号 + 短信验证码登录，JSON 可带 `slot`=`main` / `sub1`~`sub5` |
| `/api/login/logout` | POST | 清除指定账号的登录 Cookie，JSON `{ "slot": "main" }` 或 `{ "slot": "sub1" }`~`sub5` |
| `/api/info` | GET | 服务信息、支持的音质与实际下载目录 |

详细请求/响应示例及错误码见 [docs/使用文档.md](./docs/使用文档.md)。

## 注意事项

- 必须使用黑胶会员账号的 Cookie 才能解析高音质资源，Cookie 失效后可在 `/login` 重新登录（扫码、手机验证码或导入 Cookie）。主账号无 VIP 时会自动使用有 VIP 的子账号；所有已登录账号都没有 VIP 时仍使用主账号，高音质解析可能失败。
- 网页登录成功后会覆盖当前所选账号的 Cookie：主账号覆盖项目根目录的 `cookie.txt`，子账号覆盖 `accounts/cookie_sub_1.txt` ~ `cookie_sub_5.txt`；兼容传入 `slot=sub` 时按子账号1处理。
- 歌单曲目默认每页 20 条，可切换 20/50/100/200/500 或自定义 1–2000；「一键下载歌单」始终下载整张歌单，不受当前页或每页条数限制。
- 批量下载与单曲下载统一保存到 `downloads/netease/`；同名文件（`歌手 - 歌名.ext`）已存在会直接跳过。
- 前端通过 `../static/` 加载样式脚本；直接双击打开 `templates/index.html` 只能查看界面，搜索/解析/下载需要后端服务运行。
- 服务默认无登录鉴权，请勿直接暴露到公网；Docker 默认开启网页访问保护，建议设置 `WEB_ACCESS_PASSWORD`。
- 本项目仅供个人学习与技术交流使用，音乐版权归网易云音乐及版权方所有，请勿用于商业用途或传播侵权内容。

## License 与致谢

- 本项目基于 [Suxiaoqinx/Netease_url](https://github.com/Suxiaoqinx/Netease_url) 修改，原项目采用 MIT License，Copyright (c) 2024 Suxiaoqinx，见 [LICENSE](./LICENSE)。
- 原项目作者另有独立开发的线上体验站（闭源），不属于本仓库 MIT 代码范围。
- 前端依赖 Bootstrap、jQuery、APlayer、Glass HQ Liquid Glass（`@glass-hq/liquid-glass`）均为 MIT License，详见 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。
- 感谢原作者 [Suxiaoqinx](https://github.com/Suxiaoqinx) 及 [Ravizhan](https://github.com/ravizhan)。
