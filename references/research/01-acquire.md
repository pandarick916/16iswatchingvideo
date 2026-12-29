# 01 · 视频获取与平台适配开源调研

> 面向：agent skill `16iswatchingvideo`  
> 调研日期：2026-12-29（HKT）  
> 范围：视频获取层（下载、平台适配、质量选择、字幕、元数据、重试/限速、插件化、安全边界）  
> 主来源：**18 个去重 URL**（16 个代码项目/工具 + 2 份官方文档）  
> 性质：只读调研。未修改任何技能、代码或依赖；仅写入本报告。

## 0. 结论先行

这轮最值得复用的不是某个平台的签名算法，而是成熟项目共同采用的分层：

**提取信息（extractor / API adapter）→ 选择格式与字幕（selection）→ 传输（downloader）→ 后处理（merge / remux / metadata）→ 状态归档（archive / record）。**

对 `16iswatchingvideo`，建议把“获取”定义成**可复查的信源采集**，而不是单纯的降采样下载：

- **主引擎用 yt-dlp，不要重写通用 downloader。** yt-dlp 的 extractor/plugin、format sort、原生断点续传、重试、字幕与 postprocessor 已覆盖大部分需求；平台专用工具只做二级 fallback。
- **画质选择服从分析目的，不追求拉满。** 默认“够清楚且兼容”的 1080p 档，保留原始格式与可用档位记录，不做分辨率放大。
- **比下载画质更贵的是字幕与元数据的来源可信度。** 人工字幕、自动字幕、平台 AI 字幕、OCR、ASR 必须分开标记；字幕抓取不应绑死在视频下载成功上。
- **幂等性由技能自己的 manifest 保证，不能只靠各工具的 archive。** 交叉平台、交叉引擎时，`platform + native_id` 才是稳定主键。
- **Cookie、逆向签名、公共托管下载 API 都不应成为默认路径。** 这些是风险与运维债务最高的部分；本轮样本里已经出现了法律函导致仓库关停、平台登录门槛导致支持被移除的实例。

---

## 1. 方法与证据口径

- 检索时间：2026-12-29。`web_search` 上游返回 HTTP 401，未用于事实判断；全部事实由 `web_fetch` 抓取官方 GitHub/Codeberg 页面、原始 README、LICENSE、commit Atom、官方文档与 shields.io 的 GitHub 元数据端点核验。
- 星标：多数来自 shields.io 的 `github/stars` JSON，页面只返回近似值（如 `219k`）；Lux 使用 GitHub REST API 的精确 `stargazers_count=31929`。星标会变化，只代表抓取时点。
- 活跃度：以对应仓库默认分支的 `commits.atom` 最近提交日期为准；README 中“latest release / version”另列。发布时间和版本号以页面可见内容为准，未做本地安装或版本探测。
- 许可证：只写 README/LICENSE/LICENSE 元数据中明确可见的文本；无法确认的写 `unknown`。这不是法律意见，尤其注意 GPL/AGPL 的代码复用义务、二进制捆绑组件的额外许可证和商标条款。
- **未做端到端下载验证**：本报告中的“支持/续传/可下载”等是项目文档与源码的声明，不代表本轮对每个平台做了真实链接测试。平台可用性、清晰度、是否需登录，可能随地区、账号、日期变化。
- 统计去重：第 3 节的 18 个编号条目是 18 个**主来源**。同一条目内的 README 原文、LICENSE、Atom、文档等只作为辅助证据，不重复计数。

---

## 2. 总览：18 个主来源

| # | 项目 / 文档 | 主 URL | 许可证（页面可见） | 星标 / 最近活动（抓取时） | 状态判断 |
|---|---|---|---|---|---|
| 1 | yt-dlp | <https://github.com/yt-dlp/yt-dlp> | Unlicense（独立二进制包含 GPLv3+ 组件） | 约 219k；master 最新 2026-12-26；2026.12.12 发布 | 高频活跃，通用主引擎 |
| 2 | yt-dlp-ejs | <https://github.com/yt-dlp/ejs> | Unlicense（wheel 含 ISC/MIT 组件） | 507；最新 2026-12-05 | 活跃，YouTube JS 运行环境组件 |
| 3 | gallery-dl | <https://codeberg.org/mikf/gallery-dl> | GPL-2.0 | Codeberg 639；GitHub 镜像约 21k；最新 2026-12-27；v1.32.23 | 高频活跃，限速/归档设计的优秀参考；主开发已迁 Codeberg |
| 4 | Lux | <https://github.com/iawia002/lux> | MIT | 31,929；master 最新 2025-12-29；API `pushed_at=2026-03-29` | 低频维护，Go 实现简洁 |
| 5 | cobalt | <https://github.com/imputnet/cobalt> | AGPL-3.0（API 目录同） | 约 48k；最新 2026-04-06；v11.7 | 活跃，API/状态机设计强 |
| 6 | youtube-dl | <https://github.com/ytdl-org/youtube-dl> | Unlicense | 约 142k；最新 2026-11-28 | 仍有维护，不可按旧 README 当成停更项目 |
| 7 | TikTokDownloader / DouK-Downloader | <https://github.com/JoeanAmier/TikTokDownloader> | GPL-3.0 | 约 18k；最新 2026-12-17；5.8 发布于 2026-09 | 活跃，但预告 6.0 大重构/Web UI 暂不可用 |
| 8 | Douyin_TikTok_Download_API（DTK） | <https://github.com/Evil0ctal/Douyin_TikTok_Download_API> | Apache-2.0 | 约 22k；最新 2026-12-25；v5.2.1 | 高频活跃，重架构（Postgres/Redis/浏览器 sidecar） |
| 9 | BBDown | <https://github.com/nilaoda/BBDown> | MIT | 约 14k；最新 2026-01-10 | 中低频活跃，Bilibili 专用能力深 |
| 10 | bilibili-API-collect | <https://github.com/SocialSisterYi/bilibili-API-collect> | unknown（GitHub 显示 not specified） | 约 20k；README 称 2026-01-28 起停止维护并永久关停 | 已弃用；法律与供应链风险样本 |
| 11 | XHS-Downloader | <https://github.com/JoeanAmier/XHS-Downloader> | GPL-3.0 | 约 14k；最新 2026-12-12；v2.9 | 活跃，小红书专用适配强 |
| 12 | NewPipe | <https://github.com/TeamNewPipe/NewPipe> | GPL-3.0-or-later | 约 42k；dev 最新 2026-12-28；0.29.4 | 活跃，Android 前端与本地状态管理 |
| 13 | NewPipe Extractor | <https://github.com/TeamNewPipe/NewPipeExtractor> | GPL-3.0-or-later | 约 2.1k；dev 最新 2026-12-22；v0.27.2 | 活跃，独立 extractor 库 |
| 14 | Seal | <https://github.com/JunkFood02/Seal> | GPL-3.0 + 名称/衍生品使用限制 | 约 32k；最新 2026-12-25，但近期多为 README 赞助信息；最后非 README 提交约 2025-04-06 | 文档活跃、代码功能近停滞 |
| 15 | youtubedl-android | <https://github.com/yausername/youtubedl-android> | GPL-3.0 | 约 1.4k；最新 2025-11-16；0.18.1 / 内嵌 yt-dlp 2025.11.12 | 低频维护，Android 打包与进程控制参考 |
| 16 | aria2 | <https://github.com/aria2/aria2> | GPL-2.0 | 约 44k；最新 2026-06-25 | 低频但仍在维护，可作可选传输加速器 |
| 17 | yt-dlp Extractors 官方 Wiki | <https://github.com/yt-dlp/yt-dlp/wiki/Extractors> | unknown（页面未标文档许可） | 官方文档；无独立发布日期 | 关键限流/PO Token 运维约束 |
| 18 | gallery-dl 官方配置/选项文档 | <https://gdl-org.github.io/docs/configuration.html> | unknown（未标文档许可） | 官方文档；与当前站点同步维护 | 限速、重试、archive、cookie 轮换的精确语义 |

> 许可证补充：Seal 的 GPLv3 之外，README 明确禁止他人用 “Seal” 名称发布下载器或其衍生品；NewPipe 名称是注册文字商标；cobalt 的公开实例/API 还有“不得未经许可用于其他项目”的边界。复用代码前必须逐目录复核。

---

## 3. 逐源笔记

### 1) yt-dlp：通用获取层的事实标准

- **主 URL**：<https://github.com/yt-dlp/yt-dlp>  
- **许可证**：Unlicense；但 README 明确说明部分发布二进制含 GPLv3+ 等其它许可代码，Windows/macOS PyInstaller 二进制是 GPLv3+ 组合作品。  
- **活跃度**：约 219k 星；master 最新提交 2026-12-26T23:39:34Z；2026-12-12 有正式发布。README 把 nightly 称为常规用户推荐频道，因为 stable 常常落后于站点变更。

**可借鉴机制（具体到模块/行为）**

1. **Extractor 与插件注册表**：`yt_dlp/plugins.py` 使用 `yt_dlp_plugins` 命名空间包，扫描用户/系统配置目录、可执行文件目录及 `PYTHONPATH` 中的插件目录，也支持 zip/whl；按 `*IE` / `*PP` 等类名后缀发现类，并把插件类**插到内置查找表前面**。插件 API 不承诺向后兼容。
   - 对技能：适配器/扩展不应硬编码进主下载循环；扩展点要有“优先级 + 显式启用 + 失败隔离”。
2. **启动性能**：`devscripts/make_lazy_extractors.py` 生成懒加载 extractor，避免启动时导入全部站点。
3. **格式选择是“过滤 + 排序”，不是写死 format_id**：`-f` 负责格式表达式，`-S/--format-sort` 排序；内置 `-t mp4` 预设的排序链是 `vcodec:h264,lang,quality,res,fps,hdr:12,acodec:aac`，并可配 `--merge-output-format mp4 --remux-video mp4`。`--check-formats` 才真正检查候选是否可下载。
4. **传输韧性**：默认 HTTP 重试 10 次、分片重试 10 次；`--retry-sleep` 支持线性/指数退避，且可分别配置 http/fragment/file_access/extractor；`--concurrent-fragments` 默认 1；默认用 `.part` 并开启续传；`--download-archive` 跳过已记录 ID；`--throttled-rate` 在发现被限速时触发重新提取；外部下载器可按协议分别指定。
5. **字幕是一等输出**：`--write-subs` 与 `--write-auto-subs` 分开；`--sub-langs` 支持正则与 `-live_chat` 等排除项；`--sub-format` 可给优先级；`--convert-subs` 支持 ass/lrc/srt/vtt；`--embed-subs` 是可选后处理，不强制烧录。
6. **后处理生命周期**：`--use-postprocessor` 的 `when` 可以是 `pre_process` / `after_filter` / `video` / `before_dl` / `post_process` / `after_move` / `after_video` / `playlist`；内置 Merger、Metadata、EmbedSubtitle、EmbedThumbnail、SubtitlesConvertor 等。内置 `--exec` 为安全限制了字段转换种类，但仍会执行命令，自动化技能不应默认开启。
7. **鉴权路径**：`--cookies`（Netscape 文件）、`--cookies-from-browser`（Chrome/Firefox/Edge 等 + keyring/profile/container）、netrc；另有 `--sleep-requests`、`--sleep-interval` 等节流。可选 `curl_cffi` 做浏览器 TLS/HTTP 指纹模拟。

**对 16iswatchingvideo 哪一部分有用**：下载获取（主引擎）、平台 fallback（extractor/插件）、元数据（info-json/模板）、质量（格式过滤排序）、稳定性（续传/重试/退避）、字幕（完整轨道）、安全（cookie/配置隔离）。

**局限/坑**

- stable 频繁落后于平台改动；README 明确说 stable 常“stale and prone to external breakage”。技能应检查版本并把 yt-dlp 当可升级依赖，而不是复制一份永不更新的脚本。
- 插件/配置默认会从用户/系统目录加载；技能若要结果可复现，需显式考虑 `--ignore-config`、`--no-plugin-dirs`。
- cookie 不是“免费解锁”：YouTube 官方 Wiki 明确警告账号可能被暂时/永久封禁；`info.json` 也可能包含个人信息。
- 依赖 ffmpeg/ffprobe、JS 运行时与 EJS；很多“只是提取失败”的报错，实际是 JS 运行时、网络或账号状态问题。
- 许可证虽然宽松，但捆绑二进制/第三方依赖不全是 Unlicense；本项目不研究 DRM 绕过，也不建议使用非公开接口的逆向签名。

**证据**：[README](https://raw.githubusercontent.com/yt-dlp/yt-dlp/master/README.md)、[plugins.py](https://raw.githubusercontent.com/yt-dlp/yt-dlp/master/yt_dlp/plugins.py)、[commits Atom](https://github.com/yt-dlp/yt-dlp/commits/master.atom)、[stars](https://img.shields.io/github/stars/yt-dlp/yt-dlp.json)。

---

### 2) yt-dlp-ejs：把 YouTube 的 JS 求解拆成独立运行时包

- **主 URL**：<https://github.com/yt-dlp/ejs>  
- **许可证**：Unlicense；预构建 wheel 中包含 meriyah（ISC）与 astring（MIT）。  
- **活跃度**：507 星；最新提交 2026-12-05；属于 yt-dlp 官方组织项目。

**可借鉴机制**

- 把“站点 JavaScript 计算”独立成包，和 Python 主包分离；README 列出支持 Deno ≥2.3、Node ≥22、QuickJS ≥2023-12-9/quickjs-ng，bun 标为 deprecated；多运行时锁定依赖并做跨运行时构建/测试。
- yt-dlp README 说明它是完整 YouTube 支持所需组件之一；实际运行时可由 yt-dlp 的 `--js-runtimes` 选择，默认只启用 Deno，Node/QuickJS 需显式启用。
- 这使“引擎更新”与“JS 兼容性修复”可以独立发布，也便于报错时区分“抽取器不支持”与“缺少运行时”。

**对 16iswatchingvideo 哪有用**：平台 fallback / 稳定性；尤其是 YouTube 抽取成功但格式取不到时，应检查运行时而不是直接换平台。

**局限/坑**

- 多一个运行时依赖，Windows 机器上常见“yt-dlp 报缺 JS runtime”的部署问题；技能安装说明应显式检测。
- EJS 解决 JS 计算，不等于解决 PO Token。yt-dlp Wiki 明确说 PO Token 必须外部提供，不能由 yt-dlp 自行生成。
- 运行时版本、锁文件与构建工具链跟随上游，不能冻结成永久可用。

**证据**：[README](https://raw.githubusercontent.com/yt-dlp/ejs/main/README.md)、[commits Atom](https://github.com/yt-dlp/ejs/commits/main.atom)、[stars](https://img.shields.io/github/stars/yt-dlp/ejs.json)。

---

### 3) gallery-dl：限速、归档、层级配置的最佳“参数化”样本

- **主 URL**：<https://codeberg.org/mikf/gallery-dl>（GitHub 镜像：<https://github.com/mikf/gallery-dl>）  
- **许可证**：GPL-2.0（LICENSE 原文）。  
- **活跃度**：Codeberg 639 星、GitHub 镜像约 21k；最新提交 2026-12-27；v1.32.23。官方 README 明确“Active development has moved to Codeberg”，GitHub 不是活跃真源。

**可借鉴机制**

- **提取器/配置的层级继承**：配置可按 `extractor.<option>`、`extractor.<category>.<option>`、`extractor.<category>.<subcategory>.<option>` 覆盖；父级 `PARENT>CHILD` / `PARENT>*` 可给子提取器传目录、元数据、session（含 cookies/headers）、skip 计数。对平台适配非常有用：平台级预算，具体 URL 类型覆盖。
- **强制指定提取器与外部提取器**：URL 可用 `site:URL` 强制指定；选项 `-X/--extractors PATH` 可加载外部 extractor。
- **归档与停止策略**：`--download-archive FILE` 记录成功文件并跳过；默认 `skip=true` 跳过同名已存在文件；skip 可设为 `abort:N`、`terminate:N`、`exit:N` 或按层级上卷；`-I` 输入文件在成功后注释、`-x` 成功后删除。
- **限速/重试是显式参数**：HTTP 重试默认 4；`--sleep-retries` 支持 lin/exp；`--sleep-429` 默认 60 秒；`--sleep-request` 可按提取器配置（文档示例：bilibili 3.0–6.0 秒、instagram 6.0–12.0 秒）；还有 `--sleep`、`--sleep-skip`、`--sleep-extractor`。
- **下载文件状态**：默认 `.part`，可 `--no-part`；`--no-mtime` 等；`--chunk-size` 仅影响内存块，不等同于并发。
- **Cookie 管理**：每个 extractor 可配置 cookies 文件、name/value 对象或浏览器 profile；`cookies-select` 支持 `random`/`rotate`；`cookies-update` 支持回写 cookies.txt。
- **元数据/后处理**：提供 `--write-metadata`、`--write-info-json`、`--write-tags`、postprocessor 与 `--zip`/`--cbz`；无下载的 `-s/--simulate`、`-j/--dump-json` 可用于先探查再下载。

**对 16iswatchingvideo 哪有用**：稳定性（限速、重试、skip 策略）、元数据（write-info-json）、插件化（extractor 扩展）、平台 fallback（父/子提取器配置），以及“配置参数化”的设计范式。

**局限/坑**

- 以图片/图库为主；视频 HLS/DASH 下载依赖 yt-dlp/youtube-dl（README 的 Optional 依赖说明），不适合替代视频主引擎。
- GPL-2.0 代码复用有 copyleft 义务；这次应复用其设计（尤其参数语义），不要直接搬代码。
- 各 site 的默认节流值需要长期维护；默认未特殊列出的提取器 `sleep-request` 为 0，不要误以为全局默认已经“限速”。
- 文档站是滚动文档；本轮未对文档站许可证做确认，写作 `unknown`。

**证据**：[README.rst](https://raw.githubusercontent.com/mikf/gallery-dl/master/README.rst)、[LICENSE](https://raw.githubusercontent.com/mikf/gallery-dl/master/LICENSE)、[Codeberg 页面](https://codeberg.org/mikf/gallery-dl)、[配置文档](https://gdl-org.github.io/docs/configuration.html)、[选项文档](https://gdl-org.github.io/docs/options.html)、[stars 镜像](https://img.shields.io/github/stars/mikf/gallery-dl.json)。

---

### 4) Lux：用最少代码看“.download 续传 + 直链 fallback”

- **主 URL**：<https://github.com/iawia002/lux>  
- **许可证**：MIT。  
- **活跃度**：31,929 星（GitHub API）；master 最新提交 2025-12-29；API `pushed_at=2026-03-29`（其它分支/活动，master 最近提交比星标时间早）。  

**可借鉴机制**

- **文件级断点续传**：Ctrl+C 后保留临时 `.download` 文件；用相同参数再次运行，从上次进度继续。比仅依赖 `.part` 更清楚地定义了“中断后的恢复契约”。
- **重试**：README 有 `-retry` 自动重试；但文档正文写“默认 100”、选项表写“默认 10”，两处不一致——实现时必须自己钉住默认值并以实际 `lux --help`/源码为准。
- **多线程与分片**：`-n` 默认 10；README 警告多分片时线程会进一步相乘，并给出 mgtv 开太多线程会触发 HTTP 403。
- **Fallback**：不认识的 URL 会尝试作为通用直链下载；支持 `-j` 输出提取到的 JSON、`-i` 仅显示可用流、`-f` 指定流。
- **鉴权与防盗链**：`-c` 接收 `name=value; ...` 字符串或 Netscape cookie 文件；`-r` 指定 Referer。
- **字幕**：`-C` 下载字幕、`-C -items en,zh` 选语言、`-embed` 嵌入（README 限定 YouTube）；这是较新的能力。
- **外部下载器**：`-aria2` 走 aria2 RPC；README 明确提醒“多段视频需要自己合并”。

**对 16iswatchingvideo 哪有用**：断点续传语义、直链 fallback、JSON 探针、Referer/cookie 边界、并发风险提示。

**局限/坑**

- 文档里重试默认值自相矛盾；不能把 README 当规范，必须用版本化帮助/源码确认。
- 多线程乘数危险（mgtv 403）；没有看到与 gallery-dl 同等级的全局请求节奏控制。
- Go + 每个站点独立 extractor 的维护成本高，站点覆盖与速度都不如 yt-dlp；YouTube 字幕支持也是后补。
- MIT 是真实可复用的，但仍要保留版权声明。

**证据**：[README](https://raw.githubusercontent.com/iawia002/lux/master/README.md)、[GitHub API](https://api.github.com/repos/iawia002/lux)、[commits Atom](https://github.com/iawia002/lux/commits/master.atom)。

---

### 5) cobalt：把下载能力做成状态机与能力 API

- **主 URL**：<https://github.com/imputnet/cobalt>  
- **许可证**：AGPL-3.0；API 目录 README 单独说明同许可。  
- **活跃度**：约 48k 星；最新提交 2026-04-06（v11.7）；2026-03-30 的提交移除了 Xiaohongshu 支持，原因是“posts are no longer viewable without logging in”。

**可借鉴机制**

- **请求 schema**：`POST /` 接受 `url`、`videoQuality`（枚举 `max/4320/2160/1440/1080/720/480/360/240/144`）、`audioBitrate`、`audioFormat`、`downloadMode`（`auto/audio/mute`）、`filenameStyle`、`disableMetadata`、`alwaysProxy`、`localProcessing`、`subtitleLang`；另有 YouTube codec/container、TikTok H.265 等 service-specific 参数。  
  → 把“画质/音频/容器”做成**受控枚举**，比把原始 `-f` 字符串暴露给用户更不容易出错。
- **状态机响应**：`tunnel`（代理/转码后文件）、`local-processing`（代理资源，本地合并/转码）、`redirect`、`picker`（多资源选择，如多图/轮播）、`error`。错误对象有机器可读 `code` 与可选 `context`。
- **流式/长度语义**：`/tunnel` 返回 `Content-Length`（精确）或 `Estimated-Content-Length`（估计，**不能用于严格大小校验**），并在 `RateLimit-*` 头回传限流状态。
- **鉴权与滥用边界**：支持 `Api-Key` 与短期 JWT Bearer；官方文档提醒 hosted API 有 bot protection，未经许可不应直接给其他项目用。
- **能力矩阵**：API README 逐服务列出 video+audio / only audio / metadata / rich filename 是否支持；支持不到位就明确标“不支持/不适用”。

**对 16iswatchingvideo 哪有用**：API 契约与错误模型、质量枚举、多资源 picker、限流响应、能力声明、安全边界。

**局限/坑**

- AGPL-3.0；如直接复用代码并对外提供网络服务，义务比 MIT/Unlicense 重，不能只抄实现。
- 是 Node/Express + ffmpeg 的完整服务，非本地小工具；hls-parser、youtube.js、undici 等依赖链较大。
- 平台支持会被移除（Xiaohongshu 就是一例）；其 README 的“不支持登录可见内容”路线不适合需要登录态的 skill。
- 官方明确建议自托管；公共实例可能消失/限流，不应作为产品依赖。
- “tunnel 是代理”而非“缓存”；网络故障会直接影响用户体验。

**证据**：[README](https://raw.githubusercontent.com/imputnet/cobalt/main/README.md)、[API 文档](https://raw.githubusercontent.com/imputnet/cobalt/main/docs/api.md)、[API README](https://raw.githubusercontent.com/imputnet/cobalt/main/api/README.md)、[自托管文档](https://raw.githubusercontent.com/imputnet/cobalt/main/docs/run-an-instance.md)、[commits Atom](https://github.com/imputnet/cobalt/commits/main.atom)。

---

### 6) youtube-dl：extractor 信息字典契约与测试范式

- **主 URL**：<https://github.com/ytdl-org/youtube-dl>  
- **许可证**：Unlicense（README 称 released to the public domain）。  
- **活跃度**：约 142k 星；master 最新提交 2026-11-28（安全修复 GHSA-m453-89x2-jw5g）。所以不能按 README 里“Python 2.6/2.7/3.2+”的旧文字就判定项目已停更。yt-dlp README 说的 inactive 对象是 `youtube-dlc` 分支，不是 youtube-dl 本身。

**可借鉴机制**

- **Info Extractor 数据结构契约**：README 的开发者部分规定 `id`、`title` 为必需，`url` 或 `formats` 至少有一个；其它元数据是 optional，应允许缺失、带 fallback、`fatal=False`，避免平台缺一个字段就整次提取失败。
- **回退取值**：title 可先用 JSON/metadata，再用 `og:title`；description 可同时尝试 `og:description`/`description`/`twitter:description`，用列表形式压缩 fallback。
- **正则稳健性**：README 明确建议写宽松正则、容忍属性/引号/class 变化，不为无关静态内容设硬约束。
- **测试与调试**：extractor 通过 `_TESTS` 样例驱动；有 `--write-pages`/`--dump-pages` 保存中间页面，`-v` 输出完整诊断；可通过 `YoutubeDL` 的 Python API 嵌入并加 `progress_hooks`。
- **命令行下载状态**：默认 `.part`、`--continue`、`--download-archive`、HTTP/fragment 重试、外部下载器与 `--match-filter` 等。

**对 16iswatchingvideo 哪有用**：元数据契约和容错、extractor fixture 测试、错误诊断、旧项目对比基准。

**局限/坑**

- 维护速度、站点覆盖和现代功能明显落后 yt-dlp；不应作为 YouTube 主引擎。
- README 技术信息陈旧（Python 版本、站点列表等）；必须以源码/提交为准。
- 旧版默认 param 行为（如默认 buffer、重试）不应直接继承。
- 仍是 Unlicense，但绑定的外部依赖各自有许可。

**证据**：[README](https://raw.githubusercontent.com/ytdl-org/youtube-dl/master/README.md)、[commits Atom](https://github.com/ytdl-org/youtube-dl/commits/master.atom)、[stars](https://img.shields.io/github/stars/ytdl-org/youtube-dl.json)。

---

### 7) TikTokDownloader / DouK-Downloader：暂存目录 + 下载记录 + 数据持久化

- **主 URL**：<https://github.com/JoeanAmier/TikTokDownloader>  
- **许可证**：GPL-3.0（README 免责声明明确）。  
- **活跃度**：约 18k 星；最新提交 2026-12-17（README），5.8 版本提交在 2026-09-13；项目预告 6.0 彻底重构，当前 Web UI 模式代码尚未更新、暂不可用。

**可借鉴机制**

- **先写暂存目录、完成后再移动**：README 明确“先下载至临时文件夹，下载完成后再移动至储存文件夹；程序结束清空临时文件夹”。这是避免“半成品占据最终路径”的简单可靠模式。
- **幂等记录**：自动跳过已下载文件；记录已下载作品 ID；支持账号作品增量下载；对批量/多账号下载，记录比“目录里有没有文件”更明确。
- **元数据持久化**：支持 CSV/XLSX/SQLite 保存采集数据；可保存点赞收藏等统计数据；下载与元数据持久化解耦。
- **状态与重命名**：作者昵称/标识变化时自动更新已下载文件名；可作为“内容标识与展示名分离”的实践（manifest 里应以 ID 为准）。
- **传输功能**：README 列了多线程、断点续传、文件大小上限、延时请求、代理、ffmpeg 直播下载等；并有内置延时机制避免频率过高。
- **文件完整性/图片/动图/合集**：功能列表包含文件完整性处理机制、实况/动图、图集、评论采集、直播拉流等。

**对 16iswatchingvideo 哪有用**：下载获取（平台 fallback）、稳定性（暂存/续传/跳过）、元数据（SQLite/CSV/XLSX）、质量/文件大小上限、UI/自动化接口参考。

**局限/坑**

- 依赖 Cookie 获取平台数据；浏览器读取 Cookie 功能已标注弃用；失效要手动更新。
- GPL-3.0，代码不可随意闭源复用。
- 当前架构预告大重构；Web UI 暂不可用，API/终端方式是当前较稳的接口。
- 没有公开的完整“反检测/签名算法”细节；不要把它当稳定 API 契约。
- “已记录 ID 即跳过”在文件丢失时也可能跳过，跨工具使用时需要配合 manifest 的文件存在性/校验和复查。

**证据**：[README](https://raw.githubusercontent.com/JoeanAmier/TikTokDownloader/master/README.md)、[commits Atom](https://github.com/JoeanAmier/TikTokDownloader/commits/master.atom)、[stars](https://img.shields.io/github/stars/JoeanAmier/TikTokDownloader.json)。

---

### 8) Douyin_TikTok_Download_API：把“身份、限流、熔断、错误分类”系统化

- **主 URL**：<https://github.com/Evil0ctal/Douyin_TikTok_Download_API>  
- **许可证**：Apache-2.0（README 明确，含商业使用许可）。  
- **活跃度**：约 22k 星；最新提交 2026-12-25；v5.2.1；main 是 v5，v4 在独立分支继续提供旧镜像。

**可借鉴机制**

- **URL 规范化优先于请求**：README 称支持分享短链、带分享文案的整段文字、带多个参数的作品链接；先提取链接、展开短链、校验作品 ID 是否能由平台编码产生，再做上游请求。这能显著减少无效请求。
- **身份池（适合多用户服务，不适合照搬进本地 skill）**：headless 浏览器 mint guest identity；pool 自动补充；健康等级、量化 LRU 轮换、每个身份一个 in-flight 锁、按 `(identity, endpoint)` 的 token bucket、按 endpoint 的 circuit breaker。
- **异步任务契约**：默认 202 + `task_id`，`?wait=` 回到同步；任务状态与内容归档分离。
- **统一内容模型**：项目布局明确 `models/ one content model across every platform`；平台适配器、signing、transport、scheduler 与业务服务分开。
- **可观察性**：每个请求一条结构化记录；身份/endpoint 健康度在 console 可见；错误如 `UPSTREAM_CHANGED`、`IDENTITY_LOGIN_REQUIRED` 有明确语义，而非一律 500。2026-12-25 的提交还把 `identity refused` 与 “登录身份” 区分开。
- **归档与回放**：PostgreSQL + TimescaleDB 保存已解析内容；即使上游帖子删除，仍可回放；Redis 做调度/缓存；REST/MCP/CLI 共用服务层。
- **传输**：`wreq` 做 TLS 指纹模拟；下载器用 Go sidecar；可观测性、API key scopes、argon2id 等都有明确安全边界。

**对 16iswatchingvideo 哪有用**：平台 fallback、错误分类、URL 规范化、元数据模型、可观察性；如果未来需要多用户/批量，token bucket、熔断、身份锁是可借鉴的参考，而不是初版必需。

**局限/坑**

- 很重：Postgres/TimescaleDB、Redis、浏览器 sidecar、Go downloader、三容器以上；对本地个人 skill 是过度设计。
- 平台适配与签名（a_bogus/X-Bogus 等）属于持续逆向维护，平台更新就会坏；其提交历史里就被迫修签名/风险控制/短链问题。
- 导入已登录 Cookie 有账号被限风险；README 自己也提示。
- 当前版本仍年轻（v5 重写），公共 demo 不保证可用；不能把 demo/托管服务当作生产依赖。
- Apache-2.0 对代码复用友好，但平台 ToS、签名、数据抓取合法性需要单独评估。

**证据**：[README](https://raw.githubusercontent.com/Evil0ctal/Douyin_TikTok_Download_API/main/README.md)、[commits Atom](https://github.com/Evil0ctal/Douyin_TikTok_Download_API/commits/main.atom)、[stars](https://img.shields.io/github/stars/Evil0ctal/Douyin_TikTok_Download_API.json)。

---

### 9) BBDown：Bilibili 专用质量/字幕/多 API 模式

- **主 URL**：<https://github.com/nilaoda/BBDown>  
- **许可证**：MIT。  
- **活跃度**：约 14k 星；最新提交 2026-01-10；核心更新偏慢但仍有适配。

**可借鉴机制**

- **多 API 模式**：`-tv` / `-app` / `-intl` 选择 TV/APP/国际版解析；可指定 BiliPlus host、TV host 等；同时保留 Web 默认。  
  → 平台 fallback 的合理单位是“同一适配器的不同官方接口/授权模式”，而不是无脑换第三方解析站。
- **质量与编码优先级**：`-e` 指定编码顺序（`hevc,av1,avc`）；`-q` 指定清晰度优先级（如 8K、1080P 高码率、HDR、杜比视界）；`--video-ascending`/`--audio-ascending` 可切换为最小体积优先。
- **分P/合集选择**：`-p` 支持单 P、逗号列表、范围、`ALL`、`LAST`、`LATEST`；`--delay-per-page` 控制合集分 P 间隔。
- **字幕与合并**：支持下载外挂字幕并转 SRT；可只下字幕；混流时把音频、视频、字幕、章节用 ffmpeg 或 MP4Box 合并；默认跳过 AI 字幕（README 的 `--skip-ai` 默认开启）。
- **传输**：默认多线程；可用 aria2c，默认参数含 `-x16 -s16 -j16 -k 5M`；`--use-tv-api`、自定义 upos host 等；`--save-archives-to-file` 记录已下载视频以跳过。
- **文件命名变量**：标题、P 序号、BVID/AID/CID、清晰度、分辨率、FPS、编码、码率、上传者、时间、API 类型等；适合生成可追溯的文件名。

**对 16iswatchingvideo 哪有用**：Bilibili 的二级 fallback、清晰度/编码优先级、分P节流、字幕/章节/弹幕等附加输出、批量归档。

**局限/坑**

- 只服务 Bilibili；不要把它做成通用引擎。
- TV/APP 会员清晰度需要 token/cookie；README 明确目前不自动刷新 cookie（TODO），视频/弹幕接口 host 经常变。
- 依赖 ffmpeg、MP4Box、aria2c 外部程序；部分高级功能需要 TV/APP 鉴权。
- 第三方 BiliPlus host 可能引入隐私/可用性风险；技能默认应只在官方 API/显式授权下使用，不默认路由到第三方代理。
- 2024 年后更新明显稀疏；新链接格式/API 变更可能滞后。

**证据**：[README](https://raw.githubusercontent.com/nilaoda/BBDown/master/README.md)、[LICENSE](https://raw.githubusercontent.com/nilaoda/BBDown/master/LICENSE)、[commits Atom](https://github.com/nilaoda/BBDown/commits/master.atom)、[stars](https://img.shields.io/github/stars/nilaoda/BBDown.json)。

---

### 10) bilibili-API-collect：一个“不要照搬”的活样本

- **主 URL**：<https://github.com/SocialSisterYi/bilibili-API-collect>  
- **许可证**：unknown；GitHub 显示 `not specified`。README 已不提供可核实的许可条款。  
- **状态**：约 20k 星；README 声明 **2026-01-28 起停止维护并永久关停**；称维护者收到 Bilibili 委托律师事务所的警告邮件，指控其系统性收集并公开非公开 API、调用逻辑、参数结构和访问控制/安全认证机制；随即停止维护并删除相关文档/源码。仓库提交 Atom 返回 404，进一步说明其不再作为常规公开源码源可用。

**可借鉴的具体机制**

- **没有可安全复用的运行时机制。** 唯一值得复用/借鉴的是其生命周期教训：
  - 不把“非公开接口地图 + 签名算法”作为技能核心资产；
  - 第三方 API 适配应可替换、可禁用、带明确来源与最后验证日期；
  - 平台法律/合规边界变化时，技能应能降级并给出清楚提示，而不是依赖灰色镜像。

**对 16iswatchingvideo 哪有用**：安全 / 平台 fallback / 合规风险治理。它反证了“把逆向平台接口当基础设施”的高风险。

**局限/坑**：无许可证、文档被删、维护停止、下游依赖（如 BBDown 的致谢）不能视为仍受支持；不要参考其内部 API 接入逻辑，更不要重新上传/镜像其内容。

**证据**：[README](https://raw.githubusercontent.com/SocialSisterYi/bilibili-API-collect/master/README.md)、[仓库页](https://github.com/SocialSisterYi/bilibili-API-collect)、[license 元数据](https://img.shields.io/github/license/SocialSisterYi/bilibili-API-collect.json)。

---

### 11) XHS-Downloader：小红书适配的“令牌新鲜度 + 延迟 + 记录表”

- **主 URL**：<https://github.com/JoeanAmier/XHS-Downloader>  
- **许可证**：GPL-3.0（README 免责声明明确）。  
- **活跃度**：约 14k 星；最新提交 2026-12-12；v2.9（2026-12-06）。

**可借鉴机制**

- **URL/分享文本适配**：支持 `xiaohongshu.com/explore...?xsec_token=...`、`discovery/item`、`rednote.com`、用户主页作品路径和 `xhslink.com`/`xhslink.cn` 短链；单次可输入多个用空格分隔的链接并自动提取有效链接。
- **请求节奏与重试参数**：README 二次开发示例显示 `avg_delay=6.0` 秒（均值，最小 0.1）、`max_retry=2`、`timeout=5`、`chunk=10MB`；配置表另有默认 `timeout=10`、`chunk=2MB`、`max_retry=5`，说明文档内示例/默认值也存在不一致，必须以实际版本参数表/源码为准。
- **质量偏好显式化**：`video_preference` 支持 `resolution`（分辨率优先）/`bitrate`（码率优先）/`size`（体积优先）；图片格式支持 AUTO/PNG/WEBP/JPEG/HEIC，且提示 HEIC 不总是可用。
- **记录与元数据**：下载成功的作品 ID 存 SQLite；开启 `record_data` 时作品信息存 `ExploreData.db`；`note_format` 支持 txt/md；作者别名和自动更新昵称。
- **浏览器 TLS 模拟**：`impersonate="chrome146"`（curl_cffi）作为默认浏览器模拟目标；`proxy` 与 `proxy_download` 可分开控制数据请求和文件下载的代理。
- **接口安全**：API/MCP 使用 Bearer token，与 `Volume/auth_secret.key` 绑定；这为“服务端模式”提供了最小鉴权样板。

**对 16iswatchingvideo 哪有用**：小红书平台 fallback、请求节奏（default 6s 均值）、画质偏好抽象、下载记录/元数据分离、代理拆分。

**局限/坑**

- 作品链接带日期信息，旧链接/旧 `xsec_token` 可能被风控；README 明确建议使用最新链接。
- Cookie 非强制，但不设置时视频往往只能拿低分辨率；浏览器读取 Cookie 功能已失效，需要手动获取。
- **下载记录优先于文件存在性**：默认 `download_record=true`，README 明确“即使作品文件不存在也会跳过”；重下必须先删数据库对应 ID。这是必须在技能层修正的坑。
- GPL-3.0；用户脚本/API 的浏览器权限、CORS 与安全边界需额外设计。
- Cobalt 在 2026-03 因“必须登录才能看”移除了 Xiaohongshu 支持；它说明平台登录态是持续变化的依赖。

**证据**：[README](https://raw.githubusercontent.com/JoeanAmier/XHS-Downloader/master/README.md)、[commits Atom](https://github.com/JoeanAmier/XHS-Downloader/commits/master.atom)、[stars](https://img.shields.io/github/stars/JoeanAmier/XHS-Downloader.json)。

---

### 12) NewPipe：前端如何把“官方 API → 内部 API/网站解析”作为 fallback

- **主 URL**：<https://github.com/TeamNewPipe/NewPipe>  
- **许可证**：GPL-3.0-or-later。  
- **活跃度**：约 42k 星；dev 最新 2026-12-28；0.29.4（2026-12-17 changelog）。

**可借鉴机制**

- **分层策略在 README 中明确写出**：官方 API 可用就用官方 API（如 PeerTube）；如果官方 API 对用途受限或专有（如 YouTube），则解析网站或使用内部 API。这个“official API → internal API/site parse”的顺序可直接照搬到平台适配设计。
- **不需要账号**：README 说明 NewPipe 无需任何服务账号即可订阅/看订阅流；下载视频、音频、字幕。
- **能力拆分**：4K 视频、后台音频、音频流单独加载以省流量、字幕开关、直播、无 Google Play Services 依赖；订阅/历史/播放列表保存在本地，并支持导出/导入数据库迁移。
- **Extractor 解耦**：README 说明 app 与 NewPipe Extractor 分离，新增服务要同时考虑 app 与 extractor；适合作为“UI/状态层 vs 平台解析层”边界参考。

**对 16iswatchingvideo 哪有用**：平台 fallback 策略、无账号路径、音频/字幕独立能力、离线状态/迁移设计；不是下载内核的首选。

**局限/坑**

- 只支持 5 个服务（YouTube/YouTube Music、PeerTube、Bandcamp、SoundCloud、media.ccc.de）；README 说还在为 SoundCloud/PeerTube 找维护者，YouTube 支持最好；完全没有抖音/小红书/Bilibili。
- Android 应用，不是跨平台 CLI；GPLv3，名称是注册商标。
- 无账号意味着部分内容/清晰度不可得；没有看到像 yt-dlp 那样的完整 cookie 策略。

**证据**：[README](https://raw.githubusercontent.com/TeamNewPipe/NewPipe/dev/doc/README.md)、[commits Atom](https://github.com/TeamNewPipe/NewPipe/commits/dev.atom)、[stars](https://img.shields.io/github/stars/TeamNewPipe/NewPipe.json)。

---

### 13) NewPipe Extractor：独立库 + link handler + 录制式测试

- **主 URL**：<https://github.com/TeamNewPipe/NewPipeExtractor>  
- **许可证**：GPL-3.0-or-later。  
- **活跃度**：约 2.1k 星；dev 最新 2026-12-22；v0.27.2（2026-12-19）。

**可借鉴机制**

- **可独立使用的提取库**：README 说明 NewPipe Extractor 是 NewPipe 的核心组件，但可通过 JitPack/Maven 被独立使用；app 与 extractor 是不同仓库/发布节奏。
- **LinkHandler/服务提取器边界**：README 与提交历史显示服务支持由链接处理器和服务 extractor 组成；近期提交有 LinkHandler 对非 URL 参数误判的修复、录制 mock 更新和测试回归。
- **测试资产**：README/提交显示大量 mock 响应与测试；提取器变化必须伴随测试更新（提交里可见 `Update mocks`、`Fix initializationError` 等）。
- **构建/发布**：JitPack/Maven；本地/发布版/快照版都有说明，支持把 extractor 嵌入其它 JVM 应用。

**对 16iswatchingvideo 哪有用**：extractor 适配边界、fixture/mock 驱动的回归测试、服务独立版本化发布。

**局限/坑**

- 只支持 5 个服务，JVM 技术栈，非通用多平台下载器；GPLv3。
- Mock 需要跟着上游变化更新；单纯依赖线上解析没有稳定 SLA。
- 与 NewPipe 本身耦合历史较长，独立使用需处理依赖与 Android desugaring 等要求。

**证据**：[README](https://raw.githubusercontent.com/TeamNewPipe/NewPipeExtractor/dev/README.md)、[commits Atom](https://github.com/TeamNewPipe/NewPipeExtractor/commits/dev.atom)、[stars](https://img.shields.io/github/stars/TeamNewPipe/NewPipeExtractor.json)。

---

### 14) Seal：Android yt-dlp 前端的“模板化/历史管理”能力

- **主 URL**：<https://github.com/JunkFood02/Seal>  
- **许可证**：GPL-3.0；README 另有名称使用限制：除 GPLv3 源码条款外，禁止他人用 “Seal” 名称发布下载器或其衍生品。  
- **活跃度**：约 32k 星；最新提交 2026-12-25，但抓取到的最近 20 条中多为 README 赞助信息；最后非 README 提交约 2025-04-06。  

**可借鉴机制**

- **yt-dlp 的 UI 封装**：README 称其为 yt-dlp 的简单 GUI，基于 youtubedl-android。
- **内置外部下载器**：嵌入 aria2c 作为所有下载的外部下载器；这是一个“单机 GUI 默认加速”的选择，但对分析技能未必该默认开启。
- **字幕/元数据**：支持嵌入字幕；用 mutagen 把元数据和缩略图嵌入受支持的音频。
- **自定义命令模板**：README 明确可执行 custom yt-dlp command templates；对高级用户是灵活性，对自动化技能则是安全边界（不应默认接收任意模板）。
- **下载历史与模板管理**：内置应用内下载管理与命令模板管理；适合参考“预设/历史”的用户体验。

**对 16iswatchingvideo 哪有用**：前端状态与模板化体验、字幕/元数据后处理、aria2 外部下载器配置、复用 yt-dlp 而非自研。

**局限/坑**

- 代码功能近两年基本停滞（只能从可抓取到的提交推断）；不要把它的依赖状态当活跃项目。
- Android-only，GPLv3 + 名称限制，不能复制其 UI/行为到通用技能。
- 内嵌 aria2c/ffmpeg 增加包体与多进程复杂度；对分析流程未必提高可靠性。
- 自定义命令模板若开放给普通用户，必须做参数白名单/隔离。

**证据**：[README](https://raw.githubusercontent.com/JunkFood02/Seal/main/README.md)、[commits Atom](https://github.com/JunkFood02/Seal/commits/main.atom)、[stars](https://img.shields.io/github/stars/JunkFood02/Seal.json)、[license 元数据](https://img.shields.io/github/license/JunkFood02/Seal.json)。

---

### 15) youtubedl-android：进程封装、取消、更新通道的工程细节

- **主 URL**：<https://github.com/yausername/youtubedl-android>  
- **许可证**：GPL-3.0（LICENSE 原文）。  
- **活跃度**：约 1.4k 星；最新提交 2025-11-16；0.18.1；内嵌 yt-dlp 2025.11.12；2025-11 加入 QuickJS。

**可借鉴机制**

- **把 Python + yt-dlp 打进 Android 库**：README 说明自带 yt-dlp 可执行文件和 Python；用 lazy extractors 构建（ytdlp-lazy）。
- **请求/选项模型**：`YoutubeDLRequest` 以选项列表传入，提供 `execute(request, progressCallback, processId)` 进度/ETA 回调；`destroyProcessById` 可取消下载；后续提交显示会一并清理子进程，避免 ffmpeg/aria2c 孤儿进程。
- **JSON 提取入口**：`getInfo` 等价于 `--dump-json`，可先取 `VideoInfo` 再决定下载；`-f best` 可拿音视频已合并的单流。
- **原地更新**：`updateYoutubeDL(this, updateChannel)` 支持 NIGHTLY/STABLE 通道；README 还列出 FFmpeg、Aria2c 可选模块及初始化。
- **存储边界**：Android 10+ Scoped Storage 只能用 `Download/`、`Documents/` 等可访问目录，这是移动端特有的坑。

**对 16iswatchingvideo 哪有用**：子进程生命周期与取消、版本通道更新、在移动端或受限环境下打包 yt-dlp 的方案。

**局限/坑**

- README 写“bundled Python 3.8”，但 2025-09-27 提交显示已 Bump Python 至 3.12.11；文档滞后，集成时应以实际产物为准。
- 只负责封装，没有重写站点解析；平台可用性仍完全依赖内嵌 yt-dlp 版本。
- GPLv3；APK 体积、ABI splits、Android 版本兼容性都是额外成本。
- 更新通道跟随 yt-dlp，技能还需要自己的版本检查与回滚。

**证据**：[README](https://raw.githubusercontent.com/yausername/youtubedl-android/master/README.md)、[LICENSE](https://raw.githubusercontent.com/yausername/youtubedl-android/master/LICENSE)、[commits Atom](https://github.com/yausername/youtubedl-android/commits/master.atom)、[stars](https://img.shields.io/github/stars/yausername/youtubedl-android.json)。

---

### 16) aria2：可选的“分段 + 多源”传输层

- **主 URL**：<https://github.com/aria2/aria2>  
- **许可证**：GPL-2.0。  
- **活跃度**：约 44k 星；最新提交 2026-06-25；2026-05 还有 TLS 验证修复，维护缓慢但未停。

**可借鉴机制**

- **分段下载**（segmented downloading）；HTTP(S)/FTP/SFTP/BitTorrent 多协议/多源；Metalink 分块校验（有哈希时可校验）。
- 支持 HTTP 代理/认证、Cookie 加载（Firefox/Chromium/Netscape 格式）、自定义头、持久连接。
- 速度限制/节流、JSON-RPC/XML-RPC、daemon 模式、磁盘缓存；对大批量/慢源直链可能有用。
- 它已被 yt-dlp/BBDown/Lux 作为外部 downloader 集成；BBDown 给出 `-x16 -s16 -j16 -k5M` 的典型参数。

**对 16iswatchingvideo 哪有用**：可选传输加速（大文件、直链、多源），不是主解析器；如果技能只需要稳定完成，默认并发 1 的原生下载器通常更省心。

**局限/坑**

- 多段下载的合并/完整性责任在调用方；Lux README 明确“用 aria2 需自行合并多段视频”。
- 高并发/多连接更容易触发站点 403/限流；Lux 对 mgtv 明确建议线程数 1。
- 额外二进制、版本与许可（GPL-2.0）；Android 还需要单独的 Aria2c 模块。
- 不提供平台语义（哪条流是 HDR、字幕是什么），这些仍要由 yt-dlp/平台适配处理。

**证据**：[README](https://raw.githubusercontent.com/aria2/aria2/master/README.rst)、[commits Atom](https://github.com/aria2/aria2/commits/master.atom)、[stars](https://img.shields.io/github/stars/aria2/aria2.json)、[license 元数据](https://img.shields.io/github/license/aria2/aria2.json)。

---

### 17) yt-dlp Extractors Wiki：PO Token、Cookie 与限流的一手运维约束

- **主 URL**：<https://github.com/yt-dlp/yt-dlp/wiki/Extractors>  
- **许可证**：unknown（Wiki 内容未标许可证）。  
- **活跃度**：仓库 Wiki 页面；无独立发布日期，本轮抓取时内容为最新。

**可借鉴机制/事实**

- **PO Token**：YouTube 正逐步强制要求 PO Token；yt-dlp 不能内部生成，必须外部提供。默认策略是使用当前不要求 PO Token 的客户端，但部分格式/功能会缺失；官方建议可用 `mweb` 客户端 + PO Token；这属于“外部依赖/降级”，不是技能能自行解决的签名。
- **Cookie 不是无害的**：用账号跑 yt-dlp 有被临时/永久封禁风险；只在必要时（私有播放列表、年龄限制、会员内容）用；应控制请求频率/下载量。
- **导出 Cookie 的陷阱**：YouTube 会在浏览器标签页轮换 Cookie；普通 `--cookies COOKIEFILE --cookies-from-browser` 导出的是浏览器会话，不是隔离会话的 Cookie；官方给出隐私窗口 + robots.txt 的导出流程。这提醒技能不要自动复用浏览器登录态。
- **限流数字**：默认客户端下 guest 约 300 视频/小时（约 1000 页面/播放器请求/小时）；登录账号约 2000 视频/小时（约 4000 请求/小时）；官方建议下载间加 5–10 秒延迟或使用 sleep 参数。这些数字是近似值，会变。
- **YouTube OAuth 登录已不可用**，应使用 Cookie（但要注意上述风险）。

**对 16iswatchingvideo 哪有用**：稳定性（限流/退避）、安全（Cookie 生命周期与账号风险）、平台 fallback（PO Token 不可用时明确降级，而不是无限重试）。

**局限/坑**：Wiki 是滚动文档，没有许可证/版本快照；数字是观测值不是 SLA；其中提到的绕过路径不应被扩展成“规避平台限制”的通用方案。

**证据**：[Extractors Wiki](https://github.com/yt-dlp/yt-dlp/wiki/Extractors)。

---

### 18) gallery-dl 官方配置/选项文档：把“策略”变成可审计参数

- **主 URL**：<https://gdl-org.github.io/docs/configuration.html>  
- **许可证**：unknown（文档页未标许可）。  
- **性质**：官方文档站；本轮同时抓取了 [options.html](https://gdl-org.github.io/docs/options.html)，其参数可与主 README/License 对照。

**可借鉴机制**

- **参数化重试/退避**：`--retries` 默认 4；`--sleep-retries` 支持 `lin`/`exp`；`--sleep-429` 是单独的 429 等待；`--sleep-request` 可设提取器级间隔；`--http-timeout` 默认 30 秒。
- **列表/选择输入的完成语义**：`-I` 成功后注释输入行、`-x` 成功后删除；`-e` 把失败 URL 写入错误文件；`--download-archive` 记录成功项；`--simulate` 与 `--dump-json` 可先探测。
- **Postprocessor 的存在**：`-P NAME`、`-O KEY=VALUE`、`--write-metadata`、`--write-info-json`、`--write-tags`、`--zip`/`--cbz`、`--exec`/`--exec-after`；这些说明元数据与归档动作应该在下载之后、通过可组合处理器完成。
- **遍历/过滤**：`--range`、`--post-range`、`--child-range`、`--filter`、`--tags-blacklist/whitelist`；把“要哪个”与“怎么下”分开。
- **配置文件语义**：多配置文件合并、层级覆盖、CLI 覆盖配置；配置是策略层，不应把站点规则硬编码在下载循环里。

**对 16iswatchingvideo 哪有用**：参数化限流/重试、输入状态机、先探测后下载、后处理职责分离；和 gallery-dl 项目条目互为补充。

**局限/坑**：文档是滚动版本，没有固定版本快照；文档许可未标；示例参数与各平台实际行为仍需实测。

**证据**：[配置](https://gdl-org.github.io/docs/configuration.html)、[选项](https://gdl-org.github.io/docs/options.html)。

---

## 4. 横向对照：每个问题最值得抄谁

| 问题 | 最强参考 | 可复制到技能的做法 |
|---|---|---|
| 通用视频与字幕 | yt-dlp | 用 CLI 做 extractor；不重写下载内核；对 `--write-subs` / `--write-auto-subs` 分开处理 |
| 多平台适配 | yt-dlp extractors + BBDown（B站）/ XHS-Downloader（小红书）/ DTK（抖音TikTok） | 主适配器走 yt-dlp；平台工具只在能力缺口/明确失败时 fallback |
| 官方 API vs 内部 API fallback | NewPipe / BBDown / Cobalt | 先官方/公开 API，再内部 API，再网站解析；每一步都记录来源与最后验证日期 |
| 画质选择 | yt-dlp `-S`/`-f`、Cobalt 枚举、BBDown `-q`/`-e`、XHS `video_preference` | 用**语义策略**（分辨率/编码/码率/体积上限）而不是写死格式 ID；把候选清单写入 manifest |
| 限速/退避 | gallery-dl、yt-dlp Wiki、XHS `avg_delay`、DTK token bucket | 默认保守；429 单独退避；按平台配置；记录 Retry-After；不要无限重试 |
| 断点续传/幂等 | yt-dlp `.part` + archive、Lux `.download`、TikTokDownloader 暂存+移动、aria2 分段 | 原生续传 + 技能级 canonical ID manifest + 临时目录 + 完成原子提交 |
| 元数据标准化 | yt-dlp info-json/模板、Cobalt metadata、DTK 统一 content model、XHS SQLite | 原始 JSON 保留；另生成精简 manifest；对字幕/文件/工具版本做 provenance |
| 字幕工程 | yt-dlp 字幕选项、BBDown 字幕/章节、Cobalt `subtitleLang`、Lux YouTube 字幕 | 手动/自动/平台 AI 分开；原格式 + 规范化 SRT 分开；不默认烧录/embed |
| 插件/扩展 | yt-dlp plugins、gallery-dl `-X`、NewPipe Extractor | 适配器注册 + 优先级 + 显式启用 + fixture 回归测试 |
| 安全/合规 | bilibili-API-collect 关停事件、YouTube Cookie 风险、Cobalt hosted API 限制 | 不内置签名/逆向/公共实例；Cookie 最小化、隔离、不可日志化 |

---

## 5. Top 7 可直接落地的设计决定

### 决定 1：yt-dlp 做主引擎，平台专用工具只做“有理由的 fallback”

- **落地**：先按 URL 路由到平台 adapter；adapter 声明“主引擎/二级引擎/必需鉴权/支持的字幕类型/画质上限”。yt-dlp 能处理时优先；仅当它明确返回 `unsupported`、缺少所需能力（例如 B 站 8K/HDR、抖音分享文本、XHS `xsec_token`）或主引擎探测失败时，才切换到平台工具。
- **错误分类**：`unsupported`、`auth_required`、`risk_control`、`rate_limited`、`geo_blocked`、`transient`、`extractor_broken`。鉴权/风控类不要自动连续换后端重试；应给用户明确下一步（提供 Cookie / 换链接 / 稍后重试）。
- **验收**：每个平台至少一条“yt-dlp 成功”和一条“主引擎失败、fallback 成功”的用例；manifest 记录 `engine`、`reason`、`input_url`、`canonical_url`。
- **依据**：yt-dlp 的 extractor/插件与主引擎地位；NewPipe 的官方 API→内部 API 策略；Cobalt 的 `status` 状态机。

### 决定 2：质量策略按“分析保真 + 兼容”设上限，不按“最高画质”拉满

- **落地**：默认选择 1080p 档（竖屏按 1080×1920 类预算，不按宽高任一边机械卡死）；优先 H.264/AAC/MP4，无法满足时退到最佳可合并的 `bestvideo+bestaudio`，再退到单个混合流；不做放大；允许用户显式覆盖到 4K/8K。
- **实现**：以 yt-dlp 的 `-S`/`-f` 和 `--check-formats` 为底座；把选择的 `format_id`、分辨率、编码、FPS、码率、容器、是否 remux 写入 manifest。Cobalt 的受控枚举、BBDown 的 `-q`/`-e`、XHS 的 `video_preference` 可作为 UI 语义参考。
- **验收**：对同一视频，不覆盖时稳定选中同一质量档；每个结果可在 manifest 中解释“为什么选它”；短视频/竖屏不会被误过滤。

### 决定 3：下载必须幂等且可续传，完成状态以“最终文件 + 校验”而不是退出码为准

- **落地**：使用 yt-dlp 原生 `.part`/续传与 `--download-archive` 作为传输层优化；技能自己维护**权威 manifest**，主键是 `platform + native_id`（不是 URL，不是标题）。下载到 staging 目录，完成后原子 rename 到最终路径，再计算 SHA-256、写入 `status=complete`。
- **重试**：默认保守（并发分片 1；初次不放大到 16 并发）；按错误类型有限重试；429/5xx 用指数退避 + jitter，尊重 `Retry-After`；401/403 不无限重试。
- **验收**：中途杀进程后重跑可续传/跳过；同一视频由两个引擎下载不会产生两份“看似不同”的完成记录；损坏/缺失文件不会因为旧 ID 记录被当作完成。
- **依据**：yt-dlp `.part`/archive/重试；Lux `.download`；TikTokDownloader 临时目录+移动；gallery-dl archive/skip；XHS 的“已记录但文件不存在仍跳过”是必须规避的反例。

### 决定 4：字幕独立采集、独立标记，绝不把自动字幕当人工字幕

- **落地**：先探测字幕清单（yt-dlp `--list-subs`/`--sub-langs` 或平台 API），再下载。分开保存 `subs`（人工）、`auto_subs`（自动）、平台标注的 AI 字幕；记录语言、原始格式、是否自动、是否平台生成、抓取时间。原始 VTT/SRT 原样保留，再按需生成规范化 SRT。
- **策略**：字幕抓取失败不应阻塞视频下载；视频下载失败也不应丢掉已获取的字幕。只有两种字幕都没有且用户允许时，才进入 ASR；OCR 是第三个来源，必须再单独标注。
- **验收**：manifest 能区分三类字幕；同一视频只取人工字幕时不出现 auto；原始轨道与转换后轨道都有 hash；后续分析引用字幕时能回溯到来源。
- **依据**：yt-dlp 的人/自动字幕双开关；BBDown 的 AI 字幕跳过与 SRT 转换；Cobalt 的 `subtitleLang`/`output.subtitles`；Lux 的 YouTube 字幕。

### 决定 5：一个薄的标准化 manifest，原始数据只“旁路保存”不覆盖

- **落地**：保存 `raw/extractor.json`（可为 yt-dlp `info-json` 或平台 JSON，清理明显敏感字段）和 `manifest.json`。manifest 只放稳定字段：
  - `schema_version`、`platform`、`native_id`、`canonical_url`、`input_url`、`fetched_at`
  - `engine`、`engine_version`、`adapter`、`warnings`
  - `title`、`uploader_id`、`uploader_name`、`published_at`、`duration`、`availability`
  - `media[]`：类型、路径、字节数、SHA-256、分辨率、编码、FPS、容器、原始 format_id、是否选中
  - `captions[]`：语言、kind（human/auto/ai）、format、path、hash、is_embedded
  - `source`：平台原始字段/版权许可（若有）
- **验收**：文件名可读性变化不影响主键；分析的每个断言都能追溯到 `platform + native_id + caption kind`；manifest 不包含 cookie/token/个人敏感字段。
- **依据**：yt-dlp `info-json` 但“may contain personal information”的提醒；Cobalt `metadata`；DTK 的统一 content model；TikTok/XHS 的 SQLite 持久化。

### 决定 6：默认零 Cookie、零任意插件/配置，隔离失败面

- **落地**：默认只用公开可访问内容；需要登录才启用平台级 Cookie，Cookie 文件放工作区外、受 ACL 保护、不进日志/Manifest/git。对 yt-dlp 这类会读用户配置的工具，在技能执行时显式使用隔离参数（如 `--ignore-config --no-plugin-dirs`，只开放明确的运行时/网络选项）。不使用 `--exec` 执行不受信元数据；不加载来源不明的插件/模板。
- **安全**：不内置绕过 DRM、平台风控、付费墙的逻辑；不自动从浏览器导出全量 Cookie；不把 yt-dlp info-json 或错误堆栈原样贴进用户可见输出。
- **验收**：带敏感信息的命令/日志用 `grep` 检查无 Cookie；同一链接在“用户有自定义 yt-dlp 配置”的环境下结果一致；缺少权限时返回可操作提示而不是反复重试。
- **依据**：yt-dlp cookie-browser/netrc、配置查找与插件路径、info-json 提醒；YouTube 账号封禁与 Cookie 轮换风险；XHS/TikTok 的浏览器 Cookie 读取能力被弃用。

### 决定 7：把平台能力做成 adapter 表，并用“小样本 smoke/canary”维护

- **落地**：每条平台适配声明：URL 匹配/规范化规则；首选/备选引擎；能力位（视频/音频/图集/直播/字幕/弹幕/章节）；默认质量档；认证要求；限速/延迟；最近验证日期；已知失效条件。
- **测试**：用用户自己有权使用的公开样本或本地 fixture，不提交私人 URL/Cookie；至少覆盖成功、unsupported、auth_required、rate_limited、fallback 五类；提取器变化时更新 fixture，而不是只写“看起来支持”。
- **展示**：技能输出 `ok / degraded / unsupported / auth_required`，不要只说“失败”；记录最后一次成功时间。
- **依据**：NewPipe Extractor 的 mock/测试；Cobalt 的能力矩阵与错误状态；DTK 的结构化错误与健康状态；yt-dlp 的频繁 extractor 更新。

---

## 6. 不要照搬的 3 个反模式

### 反模式 1：把非公开 API、签名算法或现成 Cookie 当“护城河”

- **证据**：bilibili-API-collect 的 README 称在收到平台委托律师函后停止维护并永久关停，文档/源码被删除；cobalt 在 2026-03-30 因小红书必须登录而移除支持；DTK/YouTube 的文档都显示平台签名/风控/客户端会持续变化。
- **代价**：仓库随时可能被下架、算法随时可能坏、许可证 unknown、账号可能被限制；这不是稳定的技术资产。
- **替代**：使用维护中的官方 extractor 与公开接口；把平台适配器隔离、可替换；失败就显式降级。不要自行实现绕过登录/风控/DRM。

### 反模式 2：追求“最高画质 + 最大线程 + 无限重试”

- **证据**：Lux README 明确警告 mgtv 多线程会导致 403，且分片与线程会相乘；yt-dlp Wiki 给出 guest ~300 视频/小时的近似限流并建议 5–10 秒间隔；gallery-dl 默认 429 等待 60 秒、XHS 默认请求间隔均值 6 秒；Cobalt 用显式限流状态。
- **代价**：触发 403/429、IP/账号风控、重试风暴、磁盘与时间浪费；对分析技能来说，4K/8K 往往不会提高字幕/OCR/ASR 的证据质量。
- **替代**：默认 1080p 档、分片并发 1、有限重试 + 退避；把“提速”当作显式用户选择，而不是默认值。

### 反模式 3：把全栈身份池/多容器系统或公共托管下载 API 当成一个本地 skill 的前置条件

- **证据**：DTK v5 的架构需要 PostgreSQL/TimescaleDB、Redis、浏览器 sidecar、Go downloader 等；Cobalt 文档明确公共 hosted API 带 bot protection，未经许可不应直接给其他项目使用，并推荐自托管。
- **代价**：本地技能启动/运维成本高、故障面大、个人冷启动慢；公共实例可能限流、下线，且引入不可控的第三方依赖和隐私风险。
- **替代**：先做单进程本地适配器；把 token bucket/熔断/重放留作未来多用户服务的扩展。需要 API 时优先本地 CLI/自托管实例，并显式记录其版本与开关。

---

## 7. 建议的落地顺序（供实现阶段参考）

1. **P0：** 固化 yt-dlp 主引擎封装、错误分类、隔离参数、版本检测；实现 manifest schema 和字幕 kind 字段（决定 1/4/5/6）。
2. **P0：** 为 YouTube、Bilibili、抖音/TikTok、小红书做最少量 smoke 样本；yt-dlp 不能处理时只接一个平台 fallback（决定 1/7）。
3. **P1：** 质量档/上限策略与 staging→atomic rename→SHA-256 的状态机；默认并发 1、429 退避（决定 2/3）。
4. **P1：** 按需接入 BBDown（B站 8K/HDR、字幕/章节）与 XHS-Downloader（`xsec_token`、笔记图集）；抖音/TikTok 的 DTK/TikTokDownloader 仅作为 fallback，并先确认是否值得其维护成本（决定 1/2/7）。
5. **P2：** 评估 gallery-dl 作为图集/画廊补充（不是视频主引擎）；评估 aria2 作为显式的大文件直链加速选项（决定 3）。

> 注：P0/P1 是建议优先级，不是本轮实测结果；每个平台的支持情况需在接入时用最新 yt-dlp 和公开链接复核。

---

## 8. 尚未解决 / 不要误读的地方

- 本轮没有实际运行 `yt-dlp`、BBDown、XHS-Downloader 等工具，没有验证具体链接能否成功、能拿到何种清晰度或何种字幕；不能把 README 的功能列表当成当前平台的 SLA。
- 没有评估 16iswatchingvideo 现有代码/提示词结构，因此 Top 7 是“获取层”的设计约束，不涉及具体文件改动。
- 平台的法律条款、版权与数据保护义务需单独评估；bilibili-API-collect 的关停说明只是一个公开可核验的风险信号，不能替代法律意见。
- 星标、最近提交是快照；Seal 的“最后非 README 提交”来自最近 20 条 Atom，不是完整历史审计。
- 文档站（yt-dlp Wiki、gallery-dl docs）没有明确许可证；代码项目的许可以 LICENSE 原文为准。

---

## 9. 来源计数与复现入口

**主来源数：18 个去重 URL**（上文 18 个编号条目）：

1. <https://github.com/yt-dlp/yt-dlp>
2. <https://github.com/yt-dlp/ejs>
3. <https://codeberg.org/mikf/gallery-dl>
4. <https://github.com/iawia002/lux>
5. <https://github.com/imputnet/cobalt>
6. <https://github.com/ytdl-org/youtube-dl>
7. <https://github.com/JoeanAmier/TikTokDownloader>
8. <https://github.com/Evil0ctal/Douyin_TikTok_Download_API>
9. <https://github.com/nilaoda/BBDown>
10. <https://github.com/SocialSisterYi/bilibili-API-collect>
11. <https://github.com/JoeanAmier/XHS-Downloader>
12. <https://github.com/TeamNewPipe/NewPipe>
13. <https://github.com/TeamNewPipe/NewPipeExtractor>
14. <https://github.com/JunkFood02/Seal>
15. <https://github.com/yausername/youtubedl-android>
16. <https://github.com/aria2/aria2>
17. <https://github.com/yt-dlp/yt-dlp/wiki/Extractors>
18. <https://gdl-org.github.io/docs/configuration.html>

**复现办法**：对以上 URL 抓取官方页面；对 1/2/3/4/5/6/7/8/9/11/12/13/14/15/16 使用对应仓库默认分支的 `commits.atom` 复核最新提交；星标可从 `https://img.shields.io/github/stars/<owner>/<repo>.json` 读取近似值，或使用 GitHub REST API（本轮部分请求遇到 rate-limit 403，未用失败请求作为事实）。

---

## 10. 一句话收束

对 `16iswatchingvideo`，**最值钱的不是“把所有平台的视频都最高清下下来”，而是把每个视频变成一份可复查的信源包：正确的平台 ID、确定的画质档、可追溯的字幕类型、原始元数据、校验和、可续传的下载记录，以及明确说“我为什么没拿到”的错误。** 先把这条证据链做好，再谈加平台、加并发、加画质。
