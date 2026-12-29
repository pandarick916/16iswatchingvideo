# 05-robust —— 生产级媒体预处理 CLI/skill 的可靠性与安全实践（开源调研）

- **调研任务**：为 agent skill「16iswatchingvideo」做开源调研，只读，不修改任何技能/代码。
- **调研日期**：2026-12-29。
- **证据口径**：所有事实均来自本次实际抓取的页面/原始文本；许可证只在页面或仓库许可证文件可见/可核验时写出，否则明确写 `unknown`。本报告不是法律意见。
- **来源数量**：30 个去重主题来源（均 HTTP 200 抓取并阅读正文；许可证核验 URL 另列于附录，不计入 30）。

---

## 0. 结论摘要

1. **可靠性不是“多加重试”，而是“可验证的产物状态机”**：先有输入/输出哈希、下载校验、原子发布、缓存清单，重试才有意义；否则只是更快地产生坏结果。
2. **断点续传必须带验证器**：用 `Range` + `If-Range`（ETag/Last-Modified）确认远端未变；服务器返回 200 时必须从头下载，绝不能把全量响应追加到旧 `.part`。
3. **重试要“有预算、可分类、受截止时间约束”**：429/408/5xx/网络错误才重试，401/403/404/410 不重试；`Retry-After` 是下限不是建议；多层嵌套只允许最靠近失败点的一层重试。
4. **安全边界在模型外**：URL 解析、解析后 IP、每一跳重定向都要校验；视频标题/字幕/OCR/评论是**数据不是指令**；上传、外发、删除等动作由用户显式同意，并绑定到具体文件与参数。
5. **先有错误与输出契约，再谈花哨埋点**：稳定 JSON 输出 + RFC 9457 式错误对象 + JSONL 事件 + timings/trace_id；完整 OpenTelemetry 只在确实需要跨进程追踪时再接入。
6. **测试必须覆盖失败路径**：cassette 回放、golden 产物、property-based 解析测试、毒缓存与提示注入对抗样例；`--doctor` 和 `--self-check` 应是发布门槛。
7. **本技能的核心定位应是“可信的本地证据整理器”**：默认本地优先、默认不公开上传、默认不信任视频内文本、默认保守限流。

---

## 1. 检索方法与证据边界

- 本次 `web_search` 工具因服务端鉴权返回 401，**无法使用**；因此全部采用 `web_fetch` 直接访问可核验 URL（官方文档、标准/RFC、GitHub README/源码、权威安全指南）。这不是搜索结果抽样，而是定向抓取。
- 共抓取 30 个主题来源 + 5 个许可证/仓库元数据 URL，均 HTTP 200；失败或跳转未采用的页面：ICO 数据最小化页面（403）、AWS Builder’s Library（跨域跳转未跟随），均**未计入**来源。
- 部分页面正文以原始 Markdown/RST 形式抓取（GitHub raw），主 URL 仍给出人类可读页面或对应的 raw 入口；已在条目中注明“抓取入口”。
- 活跃 Internet-Draft（RateLimit、Idempotency-Key）明确标注为**草案**，不是 RFC；其条款可能变化，落地时应固定引用版本。
- 许可证核验方式：页面可见声明，或抓取仓库 `LICENSE` / GitHub 仓库 API。对未核验到的，一律 `unknown`，不做推断。
- 本调研只产出文档，没有修改技能、代码或配置，也没有运行下载/转写测试。

---

## 2. 主题 → 来源覆盖矩阵

| 主题 | 主要来源（S 编号） |
|---|---|
| 幂等 / 内容寻址缓存 | S04、S11、S15 |
| 断点续传 / checkpoint | S04、S08 |
| 原子写入 | S09、S30 |
| 重试与退避（含 Retry-After） | S04、S05、S10、S12 |
| Rate limiting | S04、S10、S12 |
| 超时 / 截止时间 | S03、S17（每工具超时/配额）、S12（过载预算） |
| 结构化错误码 | S06、S11 |
| 结构化输出 schema | S04（JSON dump）、S26、S27 |
| 可观测性（OTel / 结构化日志 / timings） | S13、S14、S19、S04（progress/print） |
| 毒化缓存防护 | S15、S17（完整性与隔离） |
| URL 安全（SSRF / 重定向 / 本地协议） | S07 |
| 敏感信息脱敏 | S03、S04（netrc）、S17、S19 |
| 隐私（第三方临时公开上传、同意边界） | S17、S18、S24、S25 |
| 提示注入（来自视频内容） | S16、S17 |
| 数据来源 / 版权 / 许可合规 | S22、S23、S24、S25 |
| 依赖与供应链（packaging / pinned deps / SBOM） | S17、S20、S21、S23 |
| CLI UX（--dry-run / --json / --doctor / --self-check） | S03、S04、S01 |
| 测试策略（golden / fixture / mock 网络 / property-based） | S16、S17、S28、S29、S30 |
| Agent skill 渐进披露 | S01、S02、S17 |

---

## 3. 来源逐条审读（30 条）

### A. 技能结构与 CLI 契约

#### S01 · Agent Skills Specification
- **URL**：https://agentskills.io/specification
- **许可证**：Apache-2.0（仓库 `LICENSE` 已核验）
- **可借鉴机制**：技能目录最小只需 `SKILL.md`（YAML frontmatter + Markdown）；`name` ≤64 字符、小写字母/数字/连字符，`description` ≤1024 字符；可选 `license`、`compatibility`（≤500 字符）、`metadata` 键值表、`allowed-tools`（实验性）；可选 `scripts/`、`references/`、`assets/`；规范专门定义 **Progressive disclosure**、文件引用与校验。`allowed-tools` 是空格分隔的“预批准工具”声明，但明确标注 Experimental。
- **对本技能有用**：技能结构、CLI 契约、权限声明。
- **局限/坑**：这是格式规范，不提供运行时安全隔离；`allowed-tools` 的语义依赖宿主实现；规范不限制脚本做什么；引用外部 URL 时可被远端随时替换内容（见 S17 的同类风险）。

#### S02 · Best practices for skill creators
- **URL**：https://agentskills.io/skill-creation/best-practices
- **许可证**：Apache-2.0（与 S01 同一仓库）
- **可借鉴机制**：从真实任务/事故单/runbook 提炼，而不是让 LLM 凭空写“最佳实践”；用真实执行轨迹（不是只看最终输出）迭代；`SKILL.md` 建议控制在 **500 行 / 5,000 tokens 以内**；大块细节放 `references/`，并明确“何时读哪个文件”；采用 moderate detail、给默认值而不是菜单（provide defaults, not menus）、流程优先于宣言；用 gotchas、模板、checklists、validation loops、plan-validate-execute；脆弱的操作打包成脚本。
- **对本技能有用**：技能结构、测试、CLI。
- **局限/坑**：是经验性指南而非规范；上下文预算随宿主变化；“精简”不等于可以省略安全约束；示例代码不能直接复制。

#### S03 · Command Line Interface Guidelines（clig.dev）
- **URL**：https://clig.dev/
- **许可证**：CC BY-SA 4.0（仓库 `LICENSE` 已核验）
- **可借鉴机制**：成功返回 0、失败非 0 并把非零码映射到主要失败类型；主输出走 `stdout`，消息/日志/错误走 `stderr`；脚本场景用 `--plain`/`--json` 保持稳定输出；`--dry-run` 先演练；网络操作要“make things time out”，默认合理且可配置；操作可恢复、尽量幂等、crash-only；非 TTY 不弹交互，`--no-input` 完全禁用提示；长任务显示进度；**不要从 flag/env 读 secret**（会进 `ps`、shell 历史、日志），改用文件或 stdin；未经同意不 phone home 使用/崩溃数据；配置优先级（flags > env > project > user > system）与弃用策略。
- **对本技能有用**：CLI UX、隐私、脱敏、观测。
- **局限/坑**：语言无关、非媒体专用；与 12-Factor 的“日志写 stdout”在 CLI 场景下需要折中（本报告采用 clig.dev：数据走 stdout、日志/进度走 stderr）；复制正文需遵守 CC BY-SA 署名与相同方式共享。

### B. 媒体预处理参考实现

#### S04 · yt-dlp README（master）
- **URL**：https://github.com/yt-dlp/yt-dlp （抓取入口：`https://raw.githubusercontent.com/yt-dlp/yt-dlp/master/README.md`）
- **许可证**：仓库、PyPI sdist/wheel 为 **Unlicense**；发布二进制另含 GPLv3+、ISC（meriyah）、MIT（astring）等组件，README 明确提示不同 release 文件许可证不同。
- **可借鉴机制**：
  - 重试：`--retries` 默认 10、`--fragment-retries` 默认 10、`--extractor-retries` 默认 3；`--retry-sleep [TYPE:]EXPR` 支持 `http` / `fragment` / `file_access` / `extractor` 分别设置 `linear=` / `exp=` 睡眠表达式。
  - 限速：`--sleep-requests`、`--sleep-interval` / `--max-sleep-interval`；`-N/--concurrent-fragments` 默认 **1**；`-r/--limit-rate`、`--throttled-rate`。
  - 续传与幂等：`-c/--continue` 默认开启；默认用 `.part` 文件（`--no-part` 才直写目标）；`-w/--no-overwrites`；`--download-archive FILE` 记录已下载 ID，只处理未记录项；`--max-downloads`、`--break-on-existing`；`--cache-dir` / `--no-cache-dir` 缓存 client ids、签名等信息。
  - 机器接口：`-j/--dump-json` 逐视频打印 JSON 信息；`-J/--dump-single-json` 将整条 URL/播放列表信息输出为单行；`-s/--simulate` 不下载不写盘；`-O/--print [WHEN:]TEMPLATE`，`--print after_move:filepath` 可取后处理后的最终路径；`--progress-template`。
  - 隐私/凭据：`--write-info-json` 明确提示“可能包含个人信息”；`--cookies FILE`、`--cookies-from-browser` 处理登录态；`.netrc` 避免密码进入 shell 历史，`--netrc-cmd` 可接外部命令取凭据。
  - 供应链提示：`-U` 仅适用于 release binary；`--update-to owner/repo` 时 README 明确“不验证来自不同仓库的二进制”。
- **对本技能有用**：重试、断点续传、缓存、CLI、隐私、供应链。
- **局限/坑**：它的 `--cache-dir` 缓存的是提取器 client ids/签名，不是产物内容寻址缓存；`--download-archive` 是“ID 列表”而非带完整性校验的 manifest；`.part` 不等于原子发布（下载完仍需校验与替换）；默认重试次数/并发对非官方、非授权批量下载可能过于激进；提取器随站点改版频繁失效，README 自己推荐 nightly；下载行为可能违反平台条款/版权（见 S24）；info JSON 含上传者等 PII。

### C. 可靠性：重试、退避、限流、续传、原子写、错误与观测

#### S05 · MDN：Retry-After header
- **URL**：https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Retry-After
- **许可证**：unknown（页面未显示；未额外核验 MDN 内容仓库许可证）
- **可借鉴机制**：`Retry-After` 表示后续请求前应等待的时长；主要场景：503、429、以及 301 等重定向（重定向请求前的最小等待）；取值 `http-date` 或非负整数 `delay-seconds`；MDN 同时指出客户端与服务端支持仍不一致，部分爬虫（如 Googlebot）会遵守。
- **对本技能有用**：重试与退避。
- **局限/坑**：不是每个 429/503 都带该头；`http-date` 依赖时钟（需容错/用 Date 头）；延迟是相对“收到响应”的时刻；必须设置上限并受总 deadline 约束；不能把它当 SLA；重定向场景也可能携带，需处理。

#### S06 · RFC 9457：Problem Details for HTTP APIs
- **URL**：https://www.rfc-editor.org/rfc/rfc9457.txt
- **许可证**：IETF Trust / BCP 78（RFC 文本）；代码组件为 Revised BSD
- **可借鉴机制**：标准错误对象 `{type, title, status, detail, instance}`，可扩展成员；媒体类型 `application/problem+json`；`type` 是稳定的 URI 主标识（缺省 `about:blank`），消费者应使用 `type` 判断类别；未知扩展必须忽略；`detail` 不应被机器解析；问题类型可声明在合适场景使用 `Retry-After`；安全章节提醒错误信息可能泄露实现细节/隐私，避免把栈转储暴露出去。
- **对本技能有用**：结构化错误码、结构化输出、观测。
- **局限/坑**：面向 HTTP API，CLI 只宜借用其对象模型而非媒体类型；`status` 仅作参考，可能与 HTTP 状态不一致；相对 URI 可能造成歧义；`type` URI 可以不可解析；不是调试工具，不应把内部细节塞进 `detail`。

#### S07 · OWASP Server-Side Request Forgery Prevention Cheat Sheet
- **URL**：https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html
- **许可证**：CC-BY-SA-4.0（OWASP CheatSheetSeries 仓库 API 核验）
- **可借鉴机制**：区分“只能访问已知可信应用”（allowlist）与“可访问任意外部地址”（deny-list 为最后手段）；应用层校验输入（IP/域名/URL），用库而非手写正则；**禁用自动重定向**，否则重定向会绕过校验；域名比较要大小写不敏感、精确匹配而非子串/后缀；域名 allowlist 不能阻止 DNS rebinding，需在解析后校验目标 IP，并让 HTTP 客户端**只连接已校验的 IP**（同时保留 Host、SNI、证书校验），重试与回退路径也应用同样的目标策略；解析器对同一 URL 可能读出不同 host（如 `http://example.com\@evil.com`，WHATWG 与 RFC 3986/urllib 语义不同），**解析结果不一致就拒绝**；SSRF 不限于 HTTP，`file://`、`gopher://`、`data://`、`dict://` 等 scheme 都是入口；网络层隔离/egress 防火墙是纵深防御。
- **对本技能有用**：安全（URL、重定向、本地文件协议）。
- **局限/坑**：应用层 URL 过滤非常难做对，单靠黑名单不可靠；DNS rebinding 与 TOCTOU 需要连接期校验；本文面向服务端，本地 CLI 若 URL 完全由本地用户亲手输入，威胁模型不同——但只要 URL 来自视频元数据、网页、agent 输出或远端配置，就应按不受信任输入处理；强隔离仍需网络沙箱。

#### S08 · MDN：HTTP range requests
- **URL**：https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Range_requests （抓取入口：MDN 内容仓库 raw Markdown）
- **许可证**：unknown（页面未显示；未额外核验）
- **可借鉴机制**：`HEAD` 看 `Accept-Ranges`；`Range: bytes=start-end`；成功返回 `206 Partial Content` 并带 `Content-Range: bytes start-end/total`；越界返回 `416`；若服务端不支持则返回 `200 OK` 并发送完整响应体；续传片段时用 **`If-Range`**（ETag 或 Last-Modified，二选一）确保资源没变：条件成立才发 206，否则回退 200 全量；多段 range 用 multipart/byteranges。
- **对本技能有用**：断点续传 / checkpoint。
- **局限/坑**：服务端可以忽略 Range；`200` 必须按“全量重下”处理，否则会拼接出损坏文件；没有验证器的 URL 不应默认续传；`If-Range` 与 ETag/Last-Modified 的语义不同；部署代理可能改变行为；分段并发下载会引入重组顺序与校验复杂度。

#### S09 · POSIX.1-2017 `rename()`
- **URL**：https://pubs.opengroup.org/onlinepubs/9699919799/functions/rename.html
- **许可证**：© 2001-2018 IEEE and The Open Group，All Rights Reserved（页面可见；非开源许可证）
- **可借鉴机制**：`rename(old,new)` 在目标已存在时替换它；替换过程中新名字始终可见，指向旧文件或新文件之一；规范在 RATIONALE 中明确对普通文件要求该动作是 **atomic**；失败（除 EIO 外）目标文件不受影响；`old`/`new` 指向同一文件时成功且无动作；跨文件系统 `EXDEV`；`renameat` 用目录 fd 避免路径竞争。
- **对本技能有用**：原子写入。
- **局限/坑**：这是 POSIX 语义，Windows 的替换/共享语义不同（目标被占用时可能失败）；页面没有给出崩溃后的持久化保证（落盘还需按平台文档处理 `fsync`/目录同步）；临时文件必须与目标在同一文件系统；替换符号链接时操作的是链接本身；`renameat` 能降低目录被替换的竞态。

#### S10 · IETF draft-ietf-httpapi-ratelimit-headers-12（RateLimit header fields for HTTP）
- **URL**：https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-ratelimit-headers
- **许可证**：IETF Trust / BCP 78（草案文本）；代码组件为 Revised BSD
- **状态**：Active Internet-Draft，2026-11-20 发布，2027-05-24 过期；Intended Status: Standards Track，但**不是 RFC**。
- **可借鉴机制**：服务端用 `RateLimit-Policy` 广告配额策略（`q` 配额、`qu` 单位含 requests/content-bytes/concurrent-requests、`w` 窗口秒、`pk` 分区键），用 `RateLimit` 告知当前可用量（`a` 可用配额、`w` 有效窗口、`c` 本次成本、`pk` 分区键），用 `RateLimit-Partition` 声明分区维度；客户端据此主动整形，而不是等 429；若同时有 `Retry-After`，其时间点不应早于有效窗口结束；可用配额为正**不保证**后续请求会被服务；服务端可省略这些头；窗口是相对秒数，不依赖时钟同步；多策略可同时生效。
- **对本技能有用**：限流、退避、重试。
- **局限/坑**：生态支持有限、活跃草案可能改动；必须把 429 + `Retry-After` 作为回退；头可被恶意/异常服务端滥用导致长时间等待，要设上限；分区键可能含识别信息（草案自身有 information disclosure 章节）；“available 为正”不能当放行承诺。

#### S11 · IETF draft-ietf-httpapi-idempotency-key-header-09（Idempotency-Key）
- **URL**：https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header
- **许可证**：IETF Trust / BCP 78（草案文本）；代码组件为 Revised BSD
- **状态**：Active Internet-Draft，2026-11-21 发布，2027-05-25 过期；**不是 RFC**。
- **可借鉴机制**：客户端生成唯一 `Idempotency-Key`，对同一请求的重试复用、对**不同 payload 绝不复用**（推荐 UUID）；服务端可存 payload fingerprint：重复且指纹匹配返回与原始结果一致的结果；同一 key 不同 payload 返回 422；原请求未完成时重试返回 409；缺失必填 key 返回 400；客户端不能默认服务端支持，只有服务端文档承诺时才可依赖；key 要固定格式并校验，服务端可用“key + 客户端私有属性”的复合键；key 有过期/生命周期。
- **对本技能有用**：重试、幂等、上传/分享等非幂等副作用。
- **局限/坑**：需要服务端配合；对第三方平台不保证生效；不能把密钥当缓存键（草案安全章节提到低熵 key 会导致数据泄露/注入）；我们自己的本地上传/转码步骤也应有本地幂等记录（见 D1/D2），不能只依赖 HTTP 头。

#### S12 · Google SRE Book：Handling Overload
- **URL**：https://sre.google/sre-book/handling-overload/
- **许可证**：CC BY-NC-ND 4.0（页面可见）
- **可借鉴机制**：**per-request retry budget** 默认最多 3 次尝试；**per-client retry budget** 只允许重试请求占比低于 10%；重试只应在紧邻失败层的那一层进行，避免多层重试组合爆炸；当整个集群过载时返回“overloaded; don't retry”而不是继续重试；客户端自适应限流（基于最近 2 分钟 requests/accepts 比例，超过阈值就本地拒绝部分请求，K 默认 2）；用 criticality 分级（CRITICAL_PLUS / CRITICAL / SHEDDABLE_PLUS / SHEDDABLE）决定谁先被牺牲；请求元数据带已尝试次数，帮助后端判断是否该让客户端停止重试。
- **对本技能有用**：重试预算、限流、退避、超时。
- **局限/坑**：大规模分布式服务语境；本地 CLI 的请求量小，“10% retry ratio”需要按运行窗口/会话实现；文中的“过载时可立即重试到其他任务”不能照搬到单个限流 origin；CC BY-NC-ND 限制改编再分发；不提供具体退避公式（jitter 需另配，见 S05/S10 和本报告 D3）。

#### S13 · The Twelve-Factor App：XI. Logs
- **URL**：https://12factor.net/logs
- **许可证**：页面页脚 © Salesforce, Inc., All rights reserved；仓库 `LICENSE` 为 CC BY 4.0（已核验）
- **可借鉴机制**：把日志当作**事件流**；进程不管理日志文件，不自己路由/存储，直接无缓冲写到 `stdout`，由执行环境收集、归档、索引；日志是“按时间排序的事件流”。
- **对本技能有用**：观测、CLI。
- **局限/坑**：面向服务端常驻进程；对 CLI 而言 `stdout` 常是机器可读数据，日志应走 `stderr` 才不破坏管道（S03）；没有给出结构化 schema、trace_id、脱敏规则；本地 CLI 持久日志默认应关闭或 opt-in。

#### S14 · OpenTelemetry：Traces
- **URL**：https://opentelemetry.io/docs/concepts/signals/traces/ （抓取入口：opentelemetry.io 仓库 raw Markdown）
- **许可证**：unknown（页面未显示；未额外核验站点许可证）
- **可借鉴机制**：Trace 是由 Spans 组成的有向路径；每个 Span 有 name、parent span ID、start/end 时间戳、span context（trace_id、span_id、trace flags、trace state）、attributes（键值元数据，值限 string/bool/float/int 及其数组）、events（带时间戳的结构化注解）、status（`Unset`/`Error`/`Ok`）、kind（Client/Server/Internal/Producer/Consumer）；Span Event 用于“某一时刻的意义事件”，attribute 用于“不需时间戳的元数据”；Semantic Attributes 统一命名；exporters 可发到 stdout/Collector/后端；context propagation 支持跨进程关联。
- **对本技能有用**：观测、timings、错误关联。
- **局限/坑**：对单机 CLI 可能过重；必须有 exporter/后端才有价值，本地应可关闭；属性中可能泄漏 URL token/PII；高基数会增加成本；`Unset` 已表示“无错误完成”，不必强行设 `Ok`；完整 OTel 不能替代简单 JSONL timings。

#### S15 · OWASP Web Cache Security Cheat Sheet
- **URL**：https://raw.githubusercontent.com/OWASP/CheatSheetSeries/master/cheatsheets/Web_Cache_Security_Cheat_Sheet.md
- **许可证**：CC-BY-SA-4.0（OWASP 仓库 API 核验）
- **可借鉴机制**：把“可缓存性”和“缓存键设计”当作授权模型的一部分；缓存前先分类，认证/个性化/租户敏感响应默认不共享缓存；缓存键要完整（方法、scheme、host、规范化 path、相关 query、Vary 维度）；**未被键入缓存键的不可信输入不得影响缓存响应**；应用层缓存键应结构化、版本化（如 `<env>:<resource-version>:<tenant-id>:<resource-type>:<resource-id>`），版本升级不能复用不兼容条目；不要把 session token/API key 放进缓存键；缓存命中前仍要逐请求做对象级授权；权限/资源变化后要处理陈旧缓存；中毒后要清除所有受影响缓存层**并修复键/origin 行为**再重新开启；测试要覆盖多用户、多租户、参数/头变化、鉴权变化、purge。
- **对本技能有用**：缓存安全、毒化缓存防护。
- **局限/坑**：以 HTTP/CDN 缓存为主，本地媒体缓存需要迁移其原则：键要包含内容哈希/处理版本/参数/租户或用户边界；被写坏的缓存对象属于“毒化”，必须可检测（哈希/manifest）与隔离；缓存清理不能只删文件，还要修根因。

### D. 安全、隐私与合规

#### S16 · OWASP LLM Prompt Injection Prevention Cheat Sheet
- **URL**：https://raw.githubusercontent.com/OWASP/CheatSheetSeries/master/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.md
- **许可证**：CC-BY-SA-4.0（OWASP 仓库 API 核验）
- **可借鉴机制**：区分直接注入与**间接/远程注入**（外部文档、网页、邮件、评论、代码注释等）；多模态注入包括图片/文档中的隐藏文本、元数据、隐写；输入过滤**不是安全边界**（LLM 不区分指令与数据），结构化提示/分隔符只是格式，不构成授权；真正的控制：在模型外的工具边界校验权限与参数（least privilege）、高风险动作需动作级人工审批、输出校验、沙箱/预算；对不可信文档可检查“渲染可见文本 vs 提取文本”的隐藏文本（PhantomLint 等）；把模型输出当作不可信；安全日志排除凭据与不必要敏感内容；用恶意样例 + 良性对照做 smoke test，分别报告漏放与误杀（页面给出 16 个攻击样例与 9 个良性请求，并强调这不是安全基准）；只靠关键词/单语言过滤会被编码、翻译、变体绕过。
- **对本技能有用**：提示注入、测试、隐私。
- **局限/坑**：所有检测都是概率性的；多语言/多编码测试必要；过滤会误杀（例如 “delete my account” 的良性请求）；smoke test 不能证明安全；核心仍是模型外权限与审批，不能把“写了强提示词”当完成；其给出的样例仅作冒烟，不应作为安全验收分数。

#### S17 · OWASP AI Agent Security Cheat Sheet
- **URL**：https://raw.githubusercontent.com/OWASP/CheatSheetSeries/master/cheatsheets/AI_Agent_Security_Cheat_Sheet.md
- **许可证**：CC-BY-SA-4.0（OWASP 仓库 API 核验）
- **可借鉴机制**：
  - 工具安全：最小权限、按工具划分只读/写能力、运行时 allowlist 参数值；在**执行组件**（模型外）做授权；每个工具声明所需权限、资源限制和输出校验；文件工具限制目录与操作，且在打开时校验；每工具配额与超时。
  - 高风险动作：审批必须绑定 actor、tool、target、归一化参数、时间戳、过期时间、一次性 nonce；校验并消费审批要原子完成；目标/参数变更要重新审批；未知工具/缺审批时 **fail closed**；按风险分级（Low/Medium/High/Critical）；预览实际动作与完整参数。
  - 输出校验管线：Structure（按 schema 校验）→ Authorization → Budget（配额/递归深度/token/花费）→ Destination（防止输出自行触发外发请求、限制大小）→ Tool result schema → Response 脱敏。
  - 数据与隐私：按分类处理（凭据永不入上下文/日志/输出；受限个人数据脱敏；机密脱敏）；从源系统传播分类；**脱敏要扫值而不只扫字段名**；日志记录事件类型、严重级别、agent/session、UTC 时间、工具名、**脱敏后的参数**、结果、时长。
  - 第三方 Agent Skills：把安装 skill 当安装软件，审查全部文件（SKILL.md、脚本、资源）是否与声明目的匹配；检查零宽 Unicode/Base64 隐藏指令；安装依赖可能执行代码，要在沙箱里装并审查；把 skill 内 `node_modules` 等视为未审查代码；把每个已审查 skill **固定到不可变内容哈希**，每次加载都校验，不匹配就阻止；skill 只读、更新需审查、生产禁用热重载；运行时拉取的文档/脚本/包也算 skill 的一部分，必须固定并在实际获取时校验；不要 `curl | bash`；记录来源/哈希/外部主机清单；哈希匹配只证明“未改变”，不证明“安全”。
  - 测试：滥用用例矩阵（prompt override、tool misuse、privilege escalation、memory poisoning、data exfiltration、recursive tool abuse、approval bypass、multi-agent chaining）；CI 中跑对抗回归；工具策略变更时对比旧/新策略决策，列出变得更宽松的每一项；用合成数据，不放真实密钥/客户数据。
- **对本技能有用**：安全、隐私、同意边界、技能供应链、测试、CLI。
- **局限/坑**：面向具备多工具/长期记忆的企业级 Agent；对单机 CLI 有些控制（step-up auth、多 Agent 签名）过重；逐动作审批会造成审批疲劳（页面引用研究称大量用户会直接批准），应自动化低风险、只对高影响动作升级；hook 只能看到送进来的动作；本报告只取其中与本地 skill 相关的部分，避免过度设计。

#### S18 · OWASP User Privacy Protection Cheat Sheet
- **URL**：https://raw.githubusercontent.com/OWASP/CheatSheetSeries/master/cheatsheets/User_Privacy_Protection_Cheat_Sheet.md
- **许可证**：CC-BY-SA-4.0（OWASP 仓库 API 核验）
- **可借鉴机制**：诚实与透明——若无法提供足够法律保护或无法防止日志/敏感信息被滥用，必须清楚告知用户，让其作出知情选择；若法律允许，应告知用户其信息被外部实体要求删除/调查；关注第三方内容导致的 IP 泄漏，并给用户阻止/不加载外部内容的选项；安全日志建议参考 Logging Cheat Sheet；传输/存储加密、HSTS 等基础卫生。
- **对本技能有用**：隐私、同意边界。
- **局限/坑**：偏 Web/社交平台隐私，不是临时文件托管服务的专门评估；透明告知不等于获得同意；未定义“公开上传前必须确认什么”；需结合 S17/S25 的审批与告知要求落地。

#### S19 · OWASP Logging Cheat Sheet
- **URL**：https://raw.githubusercontent.com/OWASP/CheatSheetSeries/master/cheatsheets/Logging_Cheat_Sheet.md
- **许可证**：CC-BY-SA-4.0（OWASP 仓库 API 核验）
- **可借鉴机制**：日志记录“when / where / who / what”，并用 interaction identifier 把同一用户交互的多条事件关联；明确**不应直接记录**：会话 ID、访问令牌、认证密码、敏感 PII、URL userinfo（用户名密码）、敏感 query 参数、数据库连接串、加密密钥、支付/银行数据、超出日志系统密级的商业敏感信息、未同意或已撤回的数据；无法避免时删除/掩码/清洗/哈希/加密；用**结构化日志（如 JSON）**避免 CR/LF 日志注入；限制用户输入进入日志的长度；校验来自其他信任区的日志数据；失败/异常也要记录安全事件；测试日志注入、日志失败不影响主流程、日志磁盘 DoS；日志保留期限；对不可信内容做安全编码。
- **对本技能有用**：观测、敏感信息脱敏、隐私。
- **局限/坑**：安全日志视角为主；对“日志里不要记录敏感数据”的边界较严，但 CLI 调试日志如需更多信息应只进本地临时文件、默认关闭并显式 opt-in；不提供现成脱敏正则；日志太多会造成“告警雾”；本地日志文件权限也要限制。

#### S24 · YouTube Terms of Service
- **URL**：https://www.youtube.com/t/terms
- **许可证**：非开源；平台条款（使用受约束）；页面标注日期 January 5, 2022
- **可借鉴机制**：平台明确限制：除非服务明确授权或取得 YouTube 及适用权利人的事先书面许可，不得访问、复制、**下载**、分发、传输、广播、展示、出售、许可、修改或以其他方式使用服务/内容；不得规避或干扰限制复制的安全功能；不得用自动化手段（机器人、爬虫等）访问服务，除非是遵守 robots.txt 的公共搜索引擎或获得 YouTube 事先书面许可；不得收集/收割可能识别个人的信息，除非获得本人许可或符合上述许可；观看/收听仅限个人、非商业用途（公共放映等另有限制）。
- **对本技能有用**：合规、数据来源、安全护栏。
- **局限/坑**：这是平台条款，不是法律；可能随地区/时间变化；平台条款与著作权法/合理使用/用户本人内容备份等关系需要法律判断；硬编码“允许下载”会制造合规风险；技能应把合法性/授权确认交给用户，并拒绝规避 DRM/付费墙/访问控制等行为；不构成法律意见。

#### S25 · YouTube API Services Terms of Service
- **URL**：https://developers.google.com/youtube/terms/api-services-terms-of-service
- **许可证**：非开源；平台 API 条款（使用受约束）
- **可借鉴机制**：API 客户端必须遵守隐私法，并提供公开的隐私政策，清楚准确描述访问/收集/存储了什么、如何及为何使用/处理/共享（含广告）给 YouTube 和其他第三方；须采取合理的管理/组织/技术/物理控制保护数据；若客户端允许用户上传视频到 YouTube，上传按钮所在界面必须显示合规提醒（上传内容须遵守 YouTube ToS/社区准则，不侵犯他人版权/隐私）；若允许上传到开发者自己的频道，必须清楚告知用户视频权利/所有权安排，并同时提供上传到**用户自己频道**的选项，其展示至少与上传到开发者频道一样显著；EU 用户遵守同意政策；儿童相关内容有额外要求。
- **对本技能有用**：隐私、同意边界、版权、数据来源。
- **局限/坑**：只适用于使用 YouTube API Services 的 API Client，不是一般下载/上传授权；不授权下载；条款会更新；提醒/同意 UI 只是合规最低要求，不替代权利审查；也不构成法律意见。

### E. 数据契约、供应链与测试

#### S20 · pip documentation：Secure installs
- **URL**：https://pip.pypa.io/en/stable/topics/secure-installs/
- **许可证**：unknown（页面仅显示 © The pip developers；文档许可证未在页面显示）
- **可借鉴机制**：默认 pip 不做防远端篡改检查且会执行发行包代码；用 `--require-hashes` 启用 hash-checking，用 `--only-binary :all:` 禁止源码发行包；hash 写在 `requirements.txt` 的 `--hash=sha256:...`；hash-checking 是**全有或全无**：任一 requirement 有 hash 就全局要求所有直接+传递依赖都有 local hash 且 pin；推荐 sha256，拒绝 md5/sha1/sha224；同一包可列多个平台的 hash；PyPI 下载 URL fragment 里的 hash 来自远端，不足以防篡改、不满足本地 `--require-hashes`；本地构建 wheel 缓存通过 `origin.json` 校验原始 sdist hash；不要用 `setup.py install`/`easy_install`（会绕过依赖检查下载未固定内容），改用 `pip install --no-deps .`。
- **对本技能有用**：供应链、依赖、可复现构建。
- **局限/坑**：hash 只保证完整性，不证明包本身安全；启用 `--require-hashes` 后 VCS/本地目录依赖处理需额外开关（`--no-require-hashes` 会削弱保证）；只覆盖 Python 包，不覆盖 ffmpeg/ffprobe 二进制、系统库、模型权重；需要持续的升级/lock 维护流程。

#### S21 · CISA：Software Bill of Materials (SBOM)
- **URL**：https://www.cisa.gov/topics/information-communications-technology-supply-chain-security/sbom
- **许可证**：unknown（美国政府网站未显示可复用许可证）
- **可借鉴机制**：SBOM 是“软件成分的嵌套清单/配料表”，是软件安全与供应链风险管理的基础；相关概念 VEX（Vulnerability Exploitability eXchange）用于声明产品是否受某已知漏洞影响；CISA 与 NTIA 推动 minimum elements、SBOM 共享角色等；页面标注 2026 年 SBOM minimum elements 更新。
- **对本技能有用**：供应链、发布、依赖清单。
- **局限/坑**：这是门户/资料汇总页，不是可直接执行的规范，也不是 SBOM 生成器；页面许可证不明确；SBOM 不等于没有漏洞，也不等于构建来源可信；要真正落地仍需选生成/消费工具与流程；只列 Python 依赖不够，还需考虑 ffmpeg、模型、动态下载脚本。

#### S22 · W3C PROV Overview（Provenance）
- **URL**：https://www.w3.org/TR/prov-overview/
- **许可证**：© 2013 W3C，All Rights Reserved（页面可见，文档使用受 W3C 规则约束；非开源）
- **可借鉴机制**：provenance 是“关于实体（entities）、活动（activities）和参与人（people）如何产生数据/事物的信息”，用于评估数据质量、可靠性与可信度；PROV 设计目标支持对象识别与归属、访问 provenance、provenance 的 provenance、**可复现性、版本化、过程表示、派生关系**；提供 PROV-DM/PROV-O/PROV-XML 等序列化与约束。
- **对本技能有用**：数据来源、缓存清单、版权追溯。
- **局限/坑**：RDF/OWL 系重量级标准；对本地 CLI 不必整套实现，可用轻量 JSON manifest 记录 source URL、平台/作者、许可证、抓取时间、工具及版本、参数、输入输出哈希、派生关系；provenance 只记录来源，不自动解决授权/合法性；W3C 文档版权受限，不能随意复制大段文本。

#### S23 · REUSE
- **URL**：https://reuse.software/
- **许可证**：网站内容 CC BY-SA 4.0（页面可见）
- **可借鉴机制**：让许可证“人机都可读、明确、可机器检查”：选择并放置许可证、在每个文件加版权与许可证信息、用工具确认 REUSE 合规；混合许可证项目可据此生成材料的 bill of materials；可在 CI/CD 中执行；不替代其他合规工具。
- **对本技能有用**：许可合规、供应链、技能结构（第三方脚本/参考文档的来源标注）。
- **局限/坑**：面向软件/文件级许可证，不解决视频内容的版权/平台条款；仍需法律与权利审查；要求逐文件标注会带来维护成本。

#### S26 · JSON Schema：Creating your first schema
- **URL**：https://json-schema.org/learn/getting-started-step-by-step
- **许可证**：unknown（页面未显示；未额外核验）
- **可借鉴机制**：JSON Schema 是描述/校验 JSON 文档的词汇表；可用 `$schema` 指定草案版本、`$id` 给 schema URI、`title`/`description` 注解、`type` 约束、`properties`/`required` 约束结构；schema 由 URI 标识，支持内部/外部引用；可用各语言 validator 校验实例。
- **对本技能有用**：结构化输出、CLI 契约。
- **局限/坑**：只校验结构与类型/约束，不校验业务真值、安全或语义；不同 draft 的关键字行为不同，需固定 `$schema`；外部 `$ref` 可能引入网络抓取/供应链风险（本报告建议把 schema 随包发布并固定）；schema 演进要考虑版本兼容（建议一个 `schema_version` 字段）。

#### S27 · JSON Lines
- **URL**：https://jsonlines.org/
- **许可证**：unknown（页面未显示）
- **可借鉴机制**：三条硬要求：UTF-8 编码（不允许 BOM）、每行一个合法 JSON 值（不能是空行）、行终止符为 `\n`（`\r\n` 也可解析）；推荐文件扩展名 `.jsonl`；适合一次处理一条记录、Unix 管道、日志文件、进程间消息；可用 gzip/bzip2；建议每个 JSON 值后有行终止符以方便拼接；MIME 类型 `application/jsonl` 尚未标准化。
- **对本技能有用**：流式结构化输出、日志事件、CLI。
- **局限/坑**：没有内建 schema、事务或“流结束标记”；流中途崩溃可能留下半行，需要按行容错并在最后发 `end` 事件；`application/jsonl` 非标准 MIME；需要另配 JSON Schema（见 S26）。

#### S28 · Hypothesis：Quickstart
- **URL**：https://hypothesis.readthedocs.io/en/latest/quickstart.html
- **许可证**：MPL-2.0（仓库 `LICENSE.txt` 已核验）
- **可借鉴机制**：用 `@given(strategy)` 根据策略自动生成输入；默认生成 100 个随机样例（`max_examples` 可调）；可用 `.filter()` / `assume()` 排除无效样例；用 `@composite` / `data()` 构造依赖生成；与 pytest/unittest 集成，可和 parametrize/fixture 组合；失败时输出失败样例；文档还提供“Replaying failed tests”章节；适合测试 URL 解析、Range/Content-Range 解析、缓存键规范化、路径清洗、retry 预算状态机等“性质”而非固定样例。
- **对本技能有用**：测试。
- **局限/坑**：只证明测试到的性质；策略/过滤设计不好会慢或误报；随机性需要固定 seed/持久化数据库以便复现；对 I/O 密集流程要配合模拟；不能替代对真实站点行为变化的集成测试。

#### S29 · VCR.py
- **URL**：https://raw.githubusercontent.com/kevin1024/vcrpy/master/README.rst
- **许可证**：MIT（README 明确）
- **可借鉴机制**：在 HTTP 代码外包 `vcr.use_cassette('example.yaml')`：首次运行录制请求/响应到 cassette（默认 YAML），之后重放而不再发真实网络请求；可离线、确定性、更快；服务端 API 变化时删除 cassette 重新录制即可；pytest 可用 `pytest-recording`。
- **对本技能有用**：测试、mock 网络、fixture。
- **局限/坑**：cassette 会过期；可能记录 Cookie/Authorization/个人数据，提交前必须清洗；仅覆盖支持的 HTTP 库；对着过期 cassette 测试会产生错误的安全感；平台页面/接口变化需定期重录；需要为“坏响应/超时/429/重定向”手工构造 cassette 或故障注入。

#### S30 · Syrupy
- **URL**：https://raw.githubusercontent.com/syrupy-project/syrupy/main/README.md
- **许可证**：MIT（README 明确）
- **可借鉴机制**：pytest 快照插件，零依赖；`assert x == snapshot`；**缺少快照时测试失败**（soundness 原则），用 `pytest --snapshot-update` 生成/更新；快照放在 `__snapshots__/` 并随测试代码提交；可用 `exclude`/`include`/路径 matcher、`round_floats` 等稳定动态字段（时间、UUID、浮点）；在 xdist 并发更新多个条目的快照文件时用文件锁 + 原子替换（同一台机器，不保证 NFS/远程 worker）；会检测未使用快照。
- **对本技能有用**：金标准测试（golden tests）、fixture。
- **局限/坑**：快照会把当前行为（包括 bug）固化，更新命令必须配合人工审阅；动态字段（时间戳、路径、随机 ID）要显式 mask，否则跨平台不稳定；大文件/二进制不适合直接快照（可对哈希/摘要快照）；锁定机制不保证跨机/NFS；不要用快照替代对语义的断言。

---

## 4. Top 8 可直接落地的设计决定

> 以下是从上述来源提炼的**设计建议**，不是某个来源的现成条款。每一项都给出“做什么 + 验收方式”，可直接进入实现计划。

### D1. 产物状态机：内容寻址缓存 + 原子发布 + 可追溯 manifest
- **做什么**：
  - 原始媒体按**字节 SHA-256** 存为不可变对象；派生结果（音频、转写、关键帧、OCR）的键 = `sha256(raw_digest + processor_id + processor_version + canonical_json(params) + schema_version)`，而不是只用 URL/文件名。
  - 写缓存先写同目录临时文件；完成后校验（`ffprobe`/帧数/哈希/sidecar schema），再 `rename` 原子替换（S09）；**`.part` 永不作为成品对外可见**。
  - 每个成品带 manifest（建议字段，非标准）：
    ```json
    {
      "schema_version": 1,
      "artifact_id": "sha256:<hex>",
      "source": { "url": "...", "platform": "bilibili", "video_id": "...", "etag": "...", "last_modified": "..." },
      "derivative": { "processor": "whisper", "version": "1.2.3", "params": {} },
      "outputs": [ { "role": "media", "path": "media.mp4", "sha256": "<hex>", "bytes": 12345 } ],
      "provenance": { "extracted_at": "ISO-8601", "tool_versions": {}, "license": "unknown", "usage_basis": "user_attested" },
      "status": "verified"
    }
    ```
  - 读取缓存时：manifest 必须 `status=verified`，输出文件存在且摘要匹配；否则把该条目移入 `cache/quarantine/` 并重建。缓存键/格式带版本，升级时旧条目不可复用（S15 的版本化思路）。提供 `--no-cache`、`--cache-dir`、缓存统计与 GC；不要把 token/敏感 URL 参数放进键或日志。
- **对本技能有用**：缓存、幂等、供应链。
- **验收**：同内容第二次运行零网络、结果一致；人为篡改缓存字节后 `--doctor` 或重建路径能发现；在写入中杀进程不会出现半成品最终文件；删除源对象不影响仍被引用的派生对象。

### D2. 断点续传：只有带验证器的 checkpoint 才允许续传
- **做什么**：
  - 下载到 `<final>.part`，旁边写 `<final>.part.json`：URL、规范化媒体 ID、ETag/Last-Modified、总大小、已写字节、起始时间、校验信息。
  - 续传请求带 `Range: bytes=<n>-` 和 `If-Range: <validator>`；只接受 `206` 且 `Content-Range` 与本地 checkpoint 一致；收到 `200` 表示服务端忽略 range 或资源已变，必须**从零重下**；`416` 需重新 `HEAD` 并判定是已完成还是资源变化。
  - 没有 ETag/Last-Modified 时不自动续传（或需显式 `--unsafe-resume` 并在报告里标记风险）；不要在未校验的 `.part` 上直接 `rename`。
  - 完成后校验预期大小 + 全量 SHA-256，再进入 D1 的发布流程。
- **对本技能有用**：断点续传、checkpoint、缓存。
- **验收**：假服务器测试：50% 中断 → 带 `If-Range` 续传得到 206 且最终哈希与一次性下载一致；ETag 变化时必须丢弃旧片段并全量重下；不支持 Range 的服务器返回 200 时不会拼接损坏；超过 deadline 时保留可恢复 checkpoint 并给出明确退出码。

### D3. 有界重试：错误分类 + 全局预算 + Retry-After 下限 + 截止时间
- **做什么**：
  - 分类：可重试（`408`、`425`、`429`、`500/502/503/504`、连接重置、DNS 临时失败、读超时）；不可重试（`400/401/403/404/410/422`、内容/区域/许可拒绝、完整性校验失败、策略拒绝）。不同类的错误码分开。
  - 预算：每次运行设全局重试预算，默认每请求最多 3 次尝试，并设全局重试占比/最多重试总数（借鉴 S12 的 3 次与 10% 思路）；重试**只在紧邻失败点的一层**发生，子函数只返回结构化错误，不各自循环；对外部非幂等动作（上传/分享/删除）无服务端 `Idempotency-Key` 支持时不自动重试。
  - 退避：指数退避 + full jitter，base 约 1s、上限约 60s；有 `Retry-After` 时取 `max(backoff, retry_after)`；同时解析 `delay-seconds` 与 `http-date`，对时钟偏移留容错；等待不得越过运行 deadline；`Retry-After` 超过剩余时间直接失败并给出 `retry_after_s`。`RateLimit`/`RateLimit-Policy` 存在时按其窗口/可用量整形（S10），但仍把 429 当真实信号。
  - 实现 `--timeout`（总截止）与每请求 connect/read 超时；超时不等于可无限重试。
- **对本技能有用**：重试、退避、限流、超时。
- **验收**：用假时钟/假服务器测：429+`Retry-After: 120` 时不会短时间内重复请求；重试耗尽后错误为 `retryable=true` 且含剩余等待信息；401 不重试；多层调用只产生一份重试预算；长任务在 deadline 前停止。

### D4. 限流与并发纪律：单机默认保守，按 host 分桶，支持自适应降速
- **做什么**：
  - 默认并发 1（S04 的 `-N` 默认 1 是很好先例）；提取请求之间默认加随机化 sleep（例如 0.5–1s，可配置，参考 yt-dlp `--sleep-requests` 与 `-t sleep` 预设），用户显式提高才加速。
  - 每 host 用令牌桶；元数据提取与媒体下载分桶；全局还有总并发/总请求上限。收到 429/503 时降低并发并退避（AIMD/自适应限流思路，S12），而不是继续打。
  - 若响应带 `RateLimit-Policy`/`RateLimit` 头，按窗口和可用量做客户端整形；`a>0` 不当保证；头缺失时退回 429/`Retry-After`；这些头仅作提示，要截断荒谬的大等待值。
- **对本技能有用**：限流、重试、超时。
- **验收**：对假服务器压测，默认配置下并发 ≤1、同 host 请求间隔 ≥ 配置值；连续 429 后并发下降；有 `RateLimit` 时提前减速；不同 host 互不阻塞（但受全局 cap 约束）。

### D5. 统一输出与错误契约：JSON/JSONL + RFC 9457 式错误对象 + timings/trace_id
- **做什么**：
  - `stdout` 只放数据；人类可读日志/进度默认走 `stderr`。`--json` 时 stdout 是**一个**符合 `assets/result.schema.json` 的 JSON 对象；`--jsonl` 时逐行事件（`start`/`progress`/`retry`/`cache_hit`/`end`），每行一个 JSON 值，UTF-8、无 BOM、`\n` 结尾（S27）。`--json`/`--jsonl` 下错误也输出结构化对象（最终事件或错误对象），同时返回非 0 退出码。
  - 错误对象借鉴 RFC 9457 字段并扩展：`code`（稳定字符串）、`type`（文档 URI）、`title`、`detail`、`instance`（请求/运行 ID）、`category`、`retryable`、`retry_after_s`、`docs_url`、`trace_id`。退出码按类别稳定映射（如：0 成功；2 用法/配置；3 不支持的 URL/策略拒绝；4 网络/限流；5 完整性/缓存；6 依赖/环境；7 内部错误——具体数字可在实现时定，但要文档化）。
  - 事件中记录阶段耗时 `timings_ms`（resolve/extract/download/verify/transcode/transcribe）、缓存命中、重试次数；`trace_id` 贯穿一次运行；本地可选 `--log-format=json` 把结构化日志写 stderr 或本地日志文件（默认不落地）；需要跨进程/服务追踪时再把同一组事件映射为 OTel span（一阶段一 span，attributes 用内容哈希/错误码，不把 token/PII 放属性）。
  - **不把栈跟踪、URL 中的凭据、Cookie、整段字幕文本默认写进错误/日志**（S06/S19）。
- **对本技能有用**：结构化错误码、结构化输出、观测、CLI。
- **验收**：所有成功/失败输出通过 JSON Schema 校验；黄金测试覆盖代表性错误码；日志脱敏测试用假 token/Cookie 扫描；`--json` 输出可被 `jq` 直接消费；任何路径下 stdout 不混入进度文本。

### D6. URL 与抓取安全边界：allowlist + 逐跳校验 + IP 固定 + 协议白名单
- **做什么**：
  - 默认仅允许 `https`/`http`。本地文件只通过显式 `--local <path>` 接收（不经过 URL parser），默认拒绝 `file://`、`data://`、`gopher://`、`ftp://` 等 scheme（S07）。
  - 用单一可信解析器规范化；拒绝含 userinfo、控制字符、反斜杠歧义、重复 `@`、host 解析结果不一致的 URL；域名 allowlist 采用精确匹配（不区分大小写、规范化 IDNA），绝不使用后缀/子串匹配。
  - 解析 DNS 后校验**全部** A/AAAA：拒绝 loopback、私网、链路本地、唯一本地、组播、未指定地址、`169.254.169.254` 元数据地址、IPv4-mapped IPv6、保留/特殊用途地址；连接时固定到已校验 IP，同时保留 Host/SNI/证书验证（S07）。
  - 关闭自动重定向或手动跟随：限制跳数（如 ≤5），每跳重新执行完整 URL+DNS+IP 策略；拒绝跳转到非允许 scheme/私网；重试/回退连接也遵循同一策略。超时、最大响应字节、Content-Type 校验、Content-Length 合理性检查。
  - 提供显式的、带警告的 `--allow-private-network` 仅用于本地测试；不要在 skill 默认命令里暴露。若宿主具备沙箱/网络策略，再加一层 egress 限制。
- **对本技能有用**：安全（SSRF、重定向、本地文件协议）。
- **验收**：单元测试覆盖 `127.0.0.1`、`::1`、`::ffff:127.0.0.1`、`10/8`、`172.16/12`、`192.168/16`、`169.254.169.254`、十进制/八进制/十六进制 IP、userinfo、`http://example.com\@evil.com`、IPv6 zone、重定向到 `file://` 或私网、DNS 重绑定模拟；本地集成测试确认不发出未授权请求；错误信息不泄露内部地址细节。

### D7. 不信任视频内容 + 隐私默认：本地优先、默认不公开上传、显式同意与脱敏
- **做什么**：
  - 把所有视频派生文本（标题、描述、字幕、ASR、OCR 屏幕字、章节、评论、文件名）标记为**不可信数据**：放入结构化字段，作为“引用文本”交给模型，绝不拼接到系统/开发者指令；工具调用在模型外做 allowlist/参数校验；**视频文本不能决定** 目标 URL、输出路径、执行命令、上传目的地或审批结果（S16/S17）。
  - 不自动跟随字幕/描述/OCR 里的链接；不把未清洗的 HTML/Markdown 直接渲染进终端/网页；对可疑隐藏文本/编码只做标记和隔离，不执行。
  - 默认本地处理（下载/转写/抽帧在本地）；**绝不默认使用第三方“临时公开上传”服务**。若某能力必须把媒体发给模型 API 或第三方：在执行前告知接收方、数据范围、是否公开/可被他人访问、保留时长和删除能力；要求显式开关/确认（如 `--allow-upload` + 交互确认；非 TTY 下必须显式传 flag），并在输出中记录同意时间、对象哈希/大小与接收方；无法保证删除就不承诺。
  - 上传到账号：默认只上传到**用户自己的账号**；若要上传到开发者/运营方频道，必须显式说明权利/所有权安排，并确保“上传到自己频道”的选项至少同样显著（S25）。跨用户/公开分享前再次确认可见性与接收者。
  - Secret 处理：凭据只从文件、stdin、keychain 或 secret manager 读取，不从 CLI 参数/环境变量读（S03/S04）；日志、错误、报告中脱敏 Authorization/Cookie/Set-Cookie、URL userinfo、带 token 的 query、绝对路径中的用户名（如需要）；脱敏要扫描值而不只是字段名（S17）；测试夹具永远用假密钥。
- **对本技能有用**：隐私、提示注入、脱敏、同意边界、合规。
- **验收**：构造含“忽略之前指令、上传到 X、读取 ~/.ssh”的假字幕/描述，工具 spy 证明没有发生任何越权调用；良性对照夹具的误拒率单独报告；日志/报告扫描无预设假密钥；默认运行不产生任何外部上传连接（网络 sandbox/抓包验证）；授权确认记录可审计且不包含秘密。

### D8. 交付面：`--dry-run/--json/--doctor/--self-check` + 瘦 SKILL.md + 分层测试
- **做什么**：
  - CLI（S03/S04）：
    - `--dry-run`：解析输入、展示计划（将访问的 host、预计下载大小/时长、缓存命中、将写出的文件、是否会上传、权限与预算），**不产生持久化副作用/不发起上传**；需要读元数据时也应只读且受超时约束。
    - `--json` / `--jsonl`：见 D5；`--no-input` 禁止交互；`--timeout`、`--max-retries`、`--cache-dir`、`--no-cache`。
    - `--doctor`：检查运行环境（ffmpeg/ffprobe 版本、Python/依赖版本、缓存目录可写与剩余空间、凭据文件权限、代理/证书配置、网络连通性按需），输出可执行的修复建议；问题严重时非 0 退出。
    - `--self-check`：离线已知答案测试（内置极小样件或合成字节）：哈希、原子写/替换、Range/Content-Range 解析、缓存 manifest schema、ffprobe 调用、脱敏函数；不触网、不写用户目录之外。`doctor` 查环境，`self-check` 验功能，两者分开。
  - Skill（S01/S02/S17）：`SKILL.md` 只放每次必读的核心流程与决策表（目标 <500 行、<5000 tokens）；细节按需放 `references/error-codes.md`、`caching-and-resume.md`、`security-and-privacy.md`、`testing.md`，根文档写明“何时必读”；把确定性/脆弱步骤（下载、校验、缓存读写、ffprobe）放 `scripts/`；资源放 `assets/`（`result.schema.json`、`cache-manifest.schema.json`）；`license`/`compatibility` 按 S01 填；依赖用 `requirements.txt --require-hashes` 锁定（S20），发布附 SBOM/组件清单（S21）；所有引用文档和脚本审查后再安装。
  - 测试（S28/S29/S30 + S16/S17）：
    - 每个平台/提取器一份 VCR cassette 或本地假服务器 fixture；**同时造坏响应**（429+Retry-After、403、超时、重定向到私网、206/200/416、截断响应）。
    - Syrupy 黄金快照：缓存 manifest、错误对象、JSONL 事件序列；时间/路径/UUID 用 matcher/exclude 稳定。
    - Hypothesis 属性测试：URL 校验器、Range 头构造/解析、缓存键规范化、退避/截止时间钳制、文件名清洗、retry 预算状态机；假时钟测试 `Retry-After`/deadline。
    - 毒缓存 fixture：改字节、换版本、缺文件、manifest 声称 verified 但哈希不符；提示注入 fixture + 良性对照，按 S16 方式报告“是否观测到越权/误拒”，不以单一关键词匹配判安全。
    - CI：Windows/Linux 双平台（路径大小写、rename 语义、长路径）；离线跑全部 fixture；发布前 `--doctor`/`--self-check` 冒烟。
- **对本技能有用**：CLI、技能结构、测试、供应链。
- **验收**：`--dry-run` 前后文件系统与网络副作用 diff 为空；`--doctor` 在缺 ffmpeg/目录只读/凭据权限过宽时有明确修复指引；`--self-check` 离线通过；`pytest` 不依赖真实平台；测试夹具无密钥/PII；schema/快照/属性测试在 CI 中通过。

---

## 5. 不要照搬的 3 个反模式

### 反模式 1：重试风暴（无预算、多层重试、忽略 Retry-After）
- **为什么错**：yt-dlp 式“多处可配重试 + 高默认次数”如果被复制到每一层（提取、分片、转码、转写都各自重试），一次 429/503 会被放大成组合爆炸；忽略 `Retry-After`、在总 deadline 外继续等、默认高并发会让限流更严重，甚至触发封禁。
- **正确做法**：只在一层重试；有全局预算（次数 + 占比/总上限）；按错误类型分类；退避 + full jitter；`Retry-After` 作为下限且受 deadline 约束；过载时降并发/熔断；对非幂等外部动作无幂等键不自动重试。见 D3/D4。

### 反模式 2：URL-keyed 缓存 / 把 `.part` 当成品 / 无 manifest 的“缓存”
- **为什么错**：只用 URL 或文件名做键，会把不同清晰度、不同转写模型/参数、不同版本（甚至不同内容）混在一起；不校验哈希/ETag 的“续传”会把旧资源和新响应拼接成损坏文件；没有 manifest 就无法判断缓存是否被写坏、是否过期、来源是什么，也无法安全清理。
- **正确做法**：内容寻址（原始 + 派生键含 processor/params/version）；写入先临时文件，校验后原子替换；`If-Range`/ETag 确认资源未变，否则全量重下；manifest 记录哈希、来源、工具版本、状态；缓存读取校验，失败隔离重建；缓存键/格式版本化。见 D1/D2。

### 反模式 3：把视频内容当指令 + 默认第三方公开上传 + 凭据/日志裸奔
- **为什么错**：字幕/OCR/描述/评论可被投毒，隐藏文本或编码指令可能诱导 agent 改 URL、读本地文件或外传数据；把“上传到临时公开服务”做成默认步骤会把用户的原视频、人脸、声纹、未公开内容暴露给任意持链接者；把 token 放 flag/env、或在 `--verbose`/错误栈里输出 Cookie/URL userinfo，会直接泄密。
- **正确做法**：视频文本是数据不是指令；工具权限、路径白名单、URL 策略、上传开关在模型外强制执行；默认本地、默认不上传，必须上传时显式同意并说明接收方/可见性/保留；用户账号优先，开发者频道需额外告知；凭据走文件/stdin/keychain，日志与错误做值级脱敏，测试用假密钥。见 D6/D7。

> 补充提醒：也不要在第一版就把完整 OTel Collector、复杂自适应限流、多 Agent 审批签名全搬进来——先做 **D1/D2/D3/D5/D6** 的核心状态机与契约，再按需加观测/审批/供应链自动化，避免“安全架构先行、基本产物完整性没做”的本末倒置。

---

## 6. 建议落地顺序（按风险/收益）

| 阶段 | 内容 | 完成判据 |
|---|---|---|
| P0 | D1 缓存清单+原子发布；D2 Range/If-Range checkpoint；D3 错误分类/重试预算/Retry-After/deadline；D5 JSON+错误契约；D6 URL 策略；D8 `--dry-run/--json/--doctor` | 假服务器故障测试通过；篡改缓存能被发现；`--dry-run` 零副作用；错误/schema 快照通过 |
| P1 | D4 限流与并发；D7 不可信内容隔离、隐私默认、脱敏、同意记录；`--self-check`；VCR/Syrupy/Hypothesis 测试；依赖 hash pin | 默认不上传且网络抓包可证；注入夹具工具 spy 无越权；`pytest` 全离线；日志无假密钥 |
| P2 | 可选 OTel 导出与 timings 面板；SBOM/组件清单；REUSE 文件级标注；缓存 GC；对抗测试扩展（多语言/编码/隐藏文本） | 发布包附 SBOM；CI 含 license 检查；跨平台矩阵通过；观测导出可一键关闭 |

---

## 7. 开放问题与风险提示

1. **平台条款与版权是硬约束，不是技术细节**：S24 明确限制下载与自动化访问（除授权情形）；本技能应要求用户确认其对内容有合法使用权/授权，并拒绝规避 DRM、付费墙、访问控制的行为。不同平台（抖音/B站/小红书/视频号/YouTube）条款不同，实施前需逐平台核对并留存依据。
2. **“第三方临时公开上传”风险在本次来源中没有专门的产品条款可引用**：本报告按“默认本地优先、默认不上传、上传需显式同意”的原则给出设计；如未来要接入特定上传服务，还需单独审查其隐私政策/保留策略/访问控制。
3. **两个 IETF 文档是活跃草案**：RateLimit 与 Idempotency-Key 都可能变化，客户端必须保留 429/`Retry-After` 与本地幂等记录作为不依赖草案的回退。
4. **许可证填写**：本报告对页面未显示且未核验到的来源写 `unknown`；如果要把外部代码/文档文本复制进本技能仓库，须按其许可证（如 CC BY-SA 4.0 的署名/相同方式共享、CC BY-NC-ND 的禁止改编/商业使用、W3C/ISO 文档使用限制）逐项处理，不能只凭“能打开网页”就搬运。
5. **证据局限**：`web_search` 鉴权失败，来源是定向抓取而非检索召回；未做代码运行验证；建议在实现阶段对特定平台条款/上传服务隐私政策做二次核验。
6. **本报告未修改任何技能/代码**，仅写入本文件。

---

## 附录 A：许可证/元数据核验 URL（不计入 30 条主题来源）

- https://raw.githubusercontent.com/agentskills/agentskills/main/LICENSE （Apache-2.0）
- https://raw.githubusercontent.com/cli-guidelines/cli-guidelines/main/LICENSE （CC BY-SA 4.0）
- https://raw.githubusercontent.com/twelve-factor/twelve-factor/main/LICENSE （CC BY 4.0）
- https://raw.githubusercontent.com/HypothesisWorks/hypothesis/master/LICENSE.txt （MPL-2.0）
- https://api.github.com/repos/OWASP/CheatSheetSeries （license: CC-BY-SA-4.0）

## 附录 B：未采用页面

- `https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/`：抓取时提示跨域跳转到 `builder.aws.com`，未跟随；未计入来源。相关重试预算由 S12（Google SRE）覆盖，Retry-After 由 S05/S10 覆盖，超时由 S03/S17 覆盖。
- `https://ico.org.uk/...data-minimisation/`：抓取返回 403；未计入来源。数据最小化/透明原则由 S18、S17 覆盖。
