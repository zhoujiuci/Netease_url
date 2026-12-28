# 网易云音乐工具箱（Netease_url 修改版）

基于 [Suxiaoqinx/Netease_url](https://github.com/Suxiaoqinx/Netease_url)（MIT License）修改的个人自用版本，仅供学习交流，请勿用于商业用途或侵犯音乐版权。

支持歌曲搜索、单曲解析、歌单解析、专辑解析、音乐下载，并新增了**网页登录（扫码 / 手机验证码 / Cookie 导入）**、**主账号 / 子账号 VIP 自动切换**、**歌单后台批量下载**、**多主题皮肤**和**顶部功能标签栏**。

[使用文档](./docs/使用文档.md) · [修改说明](./docs/修改说明.txt)

## 界面预览

| 深色网易红（默认） | 浅色清爽 | 黑胶复古 | 极光蓝 |
| --- | --- | --- | --- |
| ![深色网易红](docs/screenshots/theme-dark.png) | ![浅色清爽](docs/screenshots/theme-light.png) | ![黑胶复古](docs/screenshots/theme-vinyl.png) | ![极光蓝](docs/screenshots/theme-aurora.png) |

### 登录页

![登录页](docs/screenshots/login.png)

### 网页访问保护（仅 Docker 默认开启）

![网页访问保护](docs/screenshots/web-login.png)

## 本项目修改内容

- **歌单后台批量下载**：歌单解析结果右上角可选择音质并「一键下载歌单」，后台 3 线程并发下载，单首失败自动重试 1 次；支持进度轮询、成功/失败计数、失败列表和取消任务，同一时间只运行一个批量任务。
- **多主题皮肤**：右上角皮肤栏提供「深色网易红（默认）」「浅色清爽」「黑胶复古」「极光蓝」四套主题，选择保存在浏览器 `localStorage`，刷新后保持。
- **网页访问保护（Docker 默认开启）**：Docker 部署时首次访问会先进入 `/web-login` 输入访问密码，验证后才能访问主页、`/login` 和所有 API；本地直接运行 `python backend/main.py` 默认不开启。默认密码为 `netease-url`，建议通过 `WEB_ACCESS_PASSWORD` 环境变量修改；首页右上角有「退出访问」按钮。
- **登录页**：首页右上角「登录」进入 `/login`，默认显示 **二维码扫码** 页签，也支持 **手机验证码登录**、**手动输入 Cookie 导入** 三种方式；登录页提供 **主账号 / 子账号** 两个账号槽位，主账号保存到 `cookie.txt`，子账号保存到 `accounts/cookie_sub.txt`，无需手动编辑文件，也无需重启服务。如果当前已有有效账号，二维码区域会隐藏并显示绿色「账号有效，无需扫码」提示（展示当前生效账号与 VIP 到期信息），点击「仍要扫码登录其他账号」后才会展开二维码。
- **主账号 / 子账号自动切换**：登录页会显示两个账号的登录状态、昵称和 VIP 标签，以及 VIP 剩余天数（如「VIP 还有 12 天到期」）或已过期天数（如「VIP 已过期 5 天」）；**主账号没有 VIP 时会自动切换到有 VIP 的子账号** 解析和下载；两个账号都没有 VIP 时仍使用主账号，并在登录页提示高音质可能不可用。登录前可选择「本次登录保存到：主账号 / 子账号」，Cookie 导入、二维码扫码和手机验证码都会按所选槽位保存。
- **Cookie 导入**：支持自动识别「完整 Cookie」和「仅 MUSIC_U 值」，也可以选择对应格式后导入。
- **顶部功能标签栏**：功能切换由下拉框改为顶部横向标签栏（歌曲搜索 / 单曲解析 / 歌单解析 / 专辑解析 / 音乐下载），当前选中项带红色下划线高亮。
- **前端依赖本地化**：Bootstrap、jQuery、APlayer 放入 `static/` 目录本地加载，不依赖外网 CDN。顶栏液态玻璃额外接入 MIT 协议的 `@glass-hq/liquid-glass`（放在 `static/vendor/glass-hq/`），支持 WebGL2 的现代浏览器启用真实折射液态玻璃，不支持的环境自动回退到 CSS 毛玻璃。
- **其他**：补充 `.gitignore`、`THIRD_PARTY_NOTICES.md`，并更新 README 与使用文档。

## 功能特性

- **歌曲搜索**：按关键词搜索网易云音乐库
- **单曲解析**：获取歌曲信息、歌词、封面与下载直链
- **歌单解析**：解析歌单全部曲目，支持一键批量下载
- **专辑解析**：解析专辑全部曲目
- **音乐下载**：支持多种音质，下载后自动用 ffmpeg 写入标题、歌手、专辑、封面等元数据
- **账号登录**：支持网易云 App 扫码、手机号 + 短信验证码、手动 Cookie 导入；支持主账号 / 子账号双槽位，主账号无 VIP 时自动使用有 VIP 的子账号
- **多格式输入**：支持歌曲/歌单/专辑 ID 和网易云链接

### 音质支持

| 参数 | 说明 |
|---|---|
| `standard` | 标准音质 (128kbps) |
| `exhigh` | 极高音质 (320kbps) |
| `lossless` | 无损音质 (FLAC) |
| `hires` | Hi-Res 音质 (24bit/96kHz) |
| `jyeffect` | 高清环绕声 |
| `sky` | 沉浸环绕声 |
| `jymaster` | 超清母带 |
| `vivid` | 臻音全景声 |
| `dolby` | 杜比全景声 |

> 黑胶 VIP 可用：`standard`、`exhigh`、`lossless`、`hires`、`jyeffect`；黑胶 SVIP 可用：`sky`、`jymaster`、`vivid`。实际可用音质以账号权限和歌曲版权为准。

## 目录结构

```text
Netease_url/
├── backend/                # Python 后端代码
│   ├── main.py             # Flask 主程序与接口（含网页登录、主/子账号切换、歌单批量下载）
│   ├── music_api.py        # 网易云 API 封装、账号 VIP 查询、扫码登录与 Cookie 读取
│   ├── music_downloader.py # 音乐下载与 ffmpeg 元数据写入
│   └── qr_login.py         # 命令行版二维码登录工具
├── templates/
│   ├── index.html          # Web 主页（多主题皮肤 + 顶部标签栏）
│   ├── login.html          # 网易云账号登录页（主/子账号 + 扫码/手机验证码/Cookie 导入）
│   └── web_login.html      # 网页访问保护页（仅 Docker 部署默认启用）
├── static/                 # 本地前端依赖（Bootstrap / jQuery / APlayer / Glass-HQ）
├── docker/                 # Docker 部署配置
│   ├── Dockerfile
│   └── docker-compose.yml
├── scripts/
│   ├── entrypoint.sh       # Docker 容器入口脚本
│   └── start.sh            # 安装依赖并启动服务脚本
├── docs/
│   ├── screenshots/        # README 界面预览截图（四套主题 + 登录页）
│   ├── 使用文档.md         # 详细使用与 API 文档
│   └── 修改说明.txt        # 修改记录
├── accounts/               # 子账号 Cookie 目录（运行后生成，已忽略；内含 cookie_sub.txt）
├── downloads/              # 批量下载目录（运行后生成，已忽略）
├── logs/                   # 运行日志目录（运行后生成，已忽略）
├── .env                    # 命令行入口环境变量
├── .gitignore
├── requirements.txt
├── cookie.txt.example      # Cookie 文件示例
├── LICENSE                 # MIT License（Copyright (c) 2024 Suxiaoqinx）
├── THIRD_PARTY_NOTICES.md  # 第三方库许可说明
└── README.md
```

## 快速开始

### 环境要求

- Python 3.10+（推荐 Python 3.12，与 Docker 镜像一致）
- 网易云音乐黑胶会员账号（用于获取高音质资源）
- ffmpeg（用于写入音频元数据；未安装时跳过元数据写入，不影响下载）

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

#### 3. 配置 Cookie

复制 `cookie.txt.example` 为 `cookie.txt`，填入黑胶会员账号的 Cookie：

```text
MUSIC_U=你的MUSIC_U值; os=pc; appver=8.9.75;
```

> 获取方法：登录网易云音乐网页版 → F12 开发者工具 → Network 标签页 → 复制请求头中的 Cookie。
> 也可以直接启动服务后访问 `http://localhost:5000/login`，在账号区域选择保存到「主账号」或「子账号」，再使用扫码登录、手机验证码登录或粘贴 Cookie 导入，成功后会自动写入对应文件（主账号 `cookie.txt`，子账号 `accounts/cookie_sub.txt`）。
> 主账号没有 VIP 时会自动切换到有 VIP 的子账号；两个账号都没有 VIP 时继续使用主账号，并在登录页提示高音质可能不可用。
> `cookie.txt` 与 `accounts/` 已加入 `.gitignore`，请勿提交到 GitHub。

#### 4. 启动服务

```bash
python backend/main.py
```

> 需要从项目根目录运行（IDEA 中把运行脚本设为 `backend/main.py`，工作目录保持项目根目录即可）。

#### 5. 访问界面

浏览器打开：`http://localhost:5000`，登录页：`http://localhost:5000/login`

## Docker 部署

### 完整部署示例

`docker/docker-compose.yml` 已经是完整可用的部署配置：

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
    restart: unless-stopped
```

在项目根目录执行：

```bash
# 首次启动前必须先创建 cookie.txt，否则 Docker 可能把挂载点建成目录
cp cookie.txt.example cookie.txt

# 构建并启动（修改代码、模板或 Dockerfile 后需要重新构建镜像）
docker compose -f docker/docker-compose.yml up -d --build
```

启动后访问 `http://localhost:5005`，批量下载的文件会保存到 `downloads/`（容器内为 `/app/downloads`）。

挂载默认使用相对路径（相对于 `docker/` 目录）：

- `../cookie.txt:/app/cookie.txt`：主账号 Cookie 文件，首次启动前把 `cookie.txt.example` 复制为 `cookie.txt`
- `../accounts:/app/accounts`：子账号 Cookie 目录，用于保存子账号 `accounts/cookie_sub.txt`，会自动创建
- `../downloads:/app/downloads`：下载目录，会自动创建

如果要把 Cookie 或下载目录放到 NAS 的其他位置，只需修改 `volumes` 冒号左侧的宿主机路径，右侧容器内路径保持不变，例如：

```yaml
volumes:
  - /vol1/1000/Docker/netease-url/cookie.txt:/app/cookie.txt
  - /vol1/1000/Docker/netease-url/accounts:/app/accounts
  - /vol2/1000/MainData/netease-url/downloads:/app/downloads
```

### 环境变量说明

| 变量 | 默认值 | 说明 |
|---|---|---|
| `WEB_ACCESS_ENABLED` | Docker 下为 `1` | 是否开启网页访问保护：`1/true/yes/on` 开启，`0/false` 关闭。开启后首次访问会跳转到 `/web-login`；本地直接运行 `python backend/main.py` 默认不开启 |
| `WEB_ACCESS_PASSWORD` | `netease-url` | 网页访问密码，建议修改为自己的密码。只要设置此变量就会自动开启访问保护；可在 `docker/docker-compose.yml` 的 `environment` 或飞牛容器环境变量中配置 |
| `WEB_SECRET_KEY` | 每次启动随机生成 | Flask 会话签名密钥，可选。不设置时容器重启后浏览器需要重新输入访问密码；设置固定随机字符串后可保持 7 天内的访问状态 |
| `LEVEL` | `lossless` | 来自 `.env`，传给 `scripts/entrypoint.sh` 的 `--level` 参数；当前 Web 模式仅保留传递，不影响网页下载 |
| `MODE` | `api` | 来自 `.env`，传给 `scripts/entrypoint.sh` 的 `--mode` 参数；当前 Web 模式仅保留传递 |
| `URL` | `http://127.0.0.1:5000` | 来自 `.env`，传给 `scripts/entrypoint.sh` 的 `--url` 参数；当前 Web 模式仅保留传递 |
| `TZ` | `Asia/Shanghai` | 容器时区，已在 `docker/Dockerfile` 中设置，一般无需修改 |

> 本地 `python backend/main.py` 不受影响，不会出现网页访问保护的登录页面。

## Web 界面使用

1. 右上角点击「登录」进入登录页（`/login`），默认显示 **二维码扫码** 页签，也可切换 **Cookie 导入 / 手机验证码**；已有有效账号时二维码区会改为「账号有效，无需扫码」提示，点击「仍要扫码登录其他账号」才显示二维码。先选择本次登录保存到 **主账号** 或 **子账号** 再登录，主账号 Cookie 写入 `cookie.txt`，子账号写入 `accounts/cookie_sub.txt`。主账号无 VIP 时自动改用有 VIP 的子账号，两个都无 VIP 时继续使用主账号并提示；已登录时首页右上角显示绿色圆点「已登录 · 主账号 / 子账号」。
2. 顶部标签栏切换功能：**歌曲搜索 / 单曲解析 / 歌单解析 / 专辑解析 / 音乐下载**。
3. 右上角「皮肤」栏切换主题：**深色网易红（默认）/ 浅色清爽 / 黑胶复古 / 极光蓝**。
4. 歌单解析：输入歌单 ID 或歌单链接 → 点击「解析歌单」→ 在结果卡片右上角选择音质 → 点击「一键下载歌单」→ 查看进度条、当前歌曲、成功/失败计数和失败列表，可随时取消。
5. 单曲/专辑列表中的「解析」「下载」按钮会自动跳转到对应标签页。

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
| `/health` | GET | 健康检查，返回 Cookie 状态与下载目录 |
| `/search` | GET / POST | 搜索歌曲（`keyword`/`keywords`/`q`，`limit`） |
| `/song` | GET / POST | 解析单曲（`id`/`url`，`level`，`type`=url/name/lyric/json） |
| `/playlist` | GET / POST | 解析歌单（`id`） |
| `/playlist/download` | POST | 创建歌单批量下载任务（`id` 或 `url`、`quality`、可选 `limit`） |
| `/playlist/download/status` | GET | 查询批量任务进度（`task_id`） |
| `/playlist/download/cancel` | POST | 取消批量任务（`task_id`） |
| `/album` | GET / POST | 解析专辑（`id`） |
| `/download` | GET / POST | 下载单曲文件或返回 JSON（`id`、`quality`、`format`=file/json） |
| `/api/accounts/status` | GET | 查询主账号 / 子账号的登录状态、VIP 状态和当前生效账号（`?refresh=1` 强制刷新） |
| `/api/login/status` | GET | 查询当前生效账号的登录状态（兼容旧接口） |
| `/api/login/qr` | GET / POST | 生成网易云扫码登录二维码 |
| `/api/login/qr/status` | GET | 轮询扫码状态，成功后写入 `slot` 对应账号（默认主账号 `cookie.txt`） |
| `/api/login/cookie` | POST | 手动导入 Cookie（完整 Cookie / 仅 MUSIC_U），JSON 可带 `slot`=`main` / `sub` |
| `/api/login/captcha/sent` | POST | 发送手机登录短信验证码（同手机号 60 秒限一次） |
| `/api/login/cellphone` | POST | 手机号 + 短信验证码登录，JSON 可带 `slot`=`main` / `sub` |
| `/api/login/logout` | POST | 清除指定账号的登录 Cookie，JSON `{ "slot": "main" }` 或 `{ "slot": "sub" }` |
| `/api/info` | GET | 服务信息与支持的音质 |

详细请求/响应示例及错误码见 [docs/使用文档.md](./docs/使用文档.md)。

## 注意事项

- 必须使用黑胶会员账号的 Cookie 才能解析高音质资源，Cookie 失效后可在 `/login` 重新登录（扫码、手机验证码或导入 Cookie）。主账号无 VIP 时会自动使用有 VIP 的子账号；两个账号都没有 VIP 时仍使用主账号，高音质解析可能失败。
- 网页登录成功后会覆盖当前所选账号的 Cookie：主账号覆盖项目根目录的 `cookie.txt`，子账号覆盖 `accounts/cookie_sub.txt`。
- 批量下载时同名文件（`歌手 - 歌名.ext`）已存在会直接跳过。
- 前端通过 `../static/` 加载样式脚本；直接双击打开 `templates/index.html` 只能查看界面，搜索/解析/下载需要后端服务运行。
- 服务默认无登录鉴权，请勿直接暴露到公网，避免被他人调用或写满磁盘。
- 本项目仅供个人学习与技术交流使用，音乐版权归网易云音乐及版权方所有，请勿用于商业用途或传播侵权内容。

## License 与致谢

- 本项目基于 [Suxiaoqinx/Netease_url](https://github.com/Suxiaoqinx/Netease_url) 修改，原项目采用 MIT License，Copyright (c) 2024 Suxiaoqinx，见 [LICENSE](./LICENSE)。
- 原项目作者另有独立开发的线上体验站（闭源），不属于本仓库 MIT 代码范围。
- 前端依赖 Bootstrap、jQuery、APlayer、Glass HQ Liquid Glass（`@glass-hq/liquid-glass`）均为 MIT License，详见 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。
- 感谢原作者 [Suxiaoqinx](https://github.com/Suxiaoqinx) 及 [Ravizhan](https://github.com/ravizhan)。