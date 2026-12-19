# cross-review

面向编码 agent 的评审工具箱:一个 skill,把「代码评审」从**模型给自己打分**变成
**换一个模型来审**。

[`cross-review`](skills/cross-review/SKILL.md) 写下改动的意图,把不同模型家系的独立
评审者作为并行 pane 派到同一个 Herdr tab,记录请求模型与实际模型身份,维护一次运行
内的 Finding、Observation、逐轴 Ruling 与快照佐证的 Resolution,修完只对增量复审。
默认模式是 **review-only**;`--fix` 才进入明确的勾选与授权修复流程,任何代码改动
结束后还必须跑独立的累积 Integration Gate。它要求评审者遵守的 finding 契约 ——
P0–P3 分级、`No findings.` 哨兵,以及禁止评审者编造证据的硬规矩 —— 就在它旁边:
[`references/finding-format.md`](skills/cross-review/references/finding-format.md)。

> **从 v2 升级。** 以前有第二个 skill `review-agent` 承载契约,现在已删除:重新安装
> 本仓库,并卸载你从本仓库装过的 `review-agent`。Codex 自己内置的那个 `review-agent`
> 是另一回事,不要动它。还在旧 findings 位置的模板已经过期,请按下面重新安装模板。

## 为什么要跨模型

大部分「评审一下」的提示,都是用**写代码的同一个模型**去评审。这是现有评审里最弱的
一种:评审者和作者共享同一批盲区。干净的上下文解决不了 —— **换一个模型才可以**。

同一份 diff、同一个透镜、同一份任务包的实测:

| 位置 | Claude Code | Codex | 判定 |
|---|---|---|---|
| 取消守卫只拦住了四种「已出库」状态中的一种 | P1 | P1 | 一致,同一行 |
| 退款函数可能返回负数 | P3 | P2 | 一致,**级别不同** |
| 新增公开函数没有测试 | P2 | P2 | 一致 |
| 半分在二进制浮点上舍入不一致 | P2 | — | **Codex 漏了** |
| 项目自己的钱单位规则与它自己的价格函数矛盾 | P2 | — | **Codex 漏了** |
| 同一份 diff 里删掉了一个无关文件 | P2 | P2 | **两个都抓到了** |

**并集才是发现集,不是交集。** 单跑任何一个评审团都不是答案。(这些实测发生在受信任
协议要求运行期身份证据之前;旧示例里的 CLI 名称不能当作实际模型身份证据。)

## 安装

装整个工具箱:

```bash
npx skills add https://github.com/laboberken/cross-review
```

`npx` 把 skills 放在 `~/.agents/skills/`,并链接到它检测到的各 agent 目录。
这**只是两步里的第一步**:它装的是 skill,而下面说的评审者模板不是 skill,所以它
**不会**安装模板。

Python 辅助脚本(`scripts/run_state.py`、`scripts/model_identity.py`)只用标准库,
在 PowerShell 或 POSIX shell 里都能直接运行,需要 Python 3。现有 shell 脚本
(`snapshot-baseline.sh`、模板安装脚本)通过 `sh` 运行;Windows 上 Git for Windows
提供它,模板安装另有 PowerShell 脚本。

### 第二步:评审者模板

模板承载每个评审者都要遵守的**只读契约**以及该 agent 的**启动行**。它们放在
herdr-core 自己的配置目录,`npx` 不知道这个目录。每个 agent 一个 —— `reviewer`
(Claude Code)、`reviewer-codex`、`reviewer-opencode`。

```bash
# macOS / Linux
sh ~/.agents/skills/cross-review/scripts/install-templates.sh
```

```powershell
# Windows
pwsh -File "$env:USERPROFILE\.agents\skills\cross-review\scripts\install-templates.ps1"
```

脚本会探测 `hc` 实际读取的目录,复制进去,再通过 `hc templates` 回读确认;装到了
`hc` 不看的地方以前会「报告成功但什么都没变」。`--dry-run` 只打印将使用的路径。

自己确认:

```bash
hc templates     # reviewer 命令必须包含 Edit(.git/cross-review/**)
```

`Write(...)` 规则看起来对,其实不对:Claude Code CLI 会忽略 `Write(...)` 允许规则,
需要 `Edit(...)`,它覆盖所有改文件工具。如果列表里仍是旧的 v1 允许规则,说明模板过期
了。用本仓库脚本重装;skill 自己的 `check-templates.sh` 预检会拒绝在过期契约上派单。

或者手动安装。Claude Code 原生读 `~/.claude/skills`;opencode 把它当兼容性源读;
**Codex 只读 `~/.codex/skills`**,所以共享目录需要镜像过去。

```bash
git clone https://github.com/laboberken/cross-review.git
cp -r cross-review/skills/* ~/.agents/skills/
sh ~/.agents/skills/cross-review/scripts/sync-codex-skills.sh
```

Windows PowerShell:

```powershell
git clone https://github.com/laboberken/cross-review.git
Copy-Item cross-review\skills\* "$env:USERPROFILE\.agents\skills\" -Recurse
pwsh -File "$env:USERPROFILE\.agents\skills\cross-review\scripts\sync-codex-skills.ps1"
```

可选:装斜杠命令。

```bash
mkdir -p ~/.config/opencode/commands
cp ~/.agents/skills/cross-review/commands/cross-review.md ~/.config/opencode/commands/
```

重启 agent,或执行 `/reload`。

## 使用

```bash
/cross-review                            # 工作区相对 HEAD,review-only
/cross-review --quick the auth module    # 单个 Skeptic@Correctness,最便宜的传输
/cross-review --fix the login fix        # 先出报告,再进入明确勾选流程
/cross-review HEAD~3..HEAD
```

或者直接说人话:「换个模型评审一下这个改动」「对登录修复做一次对抗式评审」。

`/cross-review` 默认是 **review-only**:导出报告以 `REVIEW COMPLETE` 和
`Integration Gate: NOT RUN` 结尾,绝不改动被评审代码。`--fix` 不是「全部都可以修」的
授权:出报告后它询问要修哪些已接受 Finding、精确修改路径和预期改动。没有勾选、
没有交互、或范围不清楚,都不改代码。不存在一键全修的开关。

### 评审团怎么跑

1. 主控写下**意图**和明确的**范围外**,并检查仓库自己的规则之间是否自相矛盾。
2. 按六层阶梯找 **spec 来源**:你说过的话、主控上下文里已有的、commit message、
   仓库自己的声明、约定扫描、最后问一次。找不到就跳过 Spec 轴并**明说跳过了**,
   绝不当作通过。
3. 给每个评审者分配**一个轴 + 一个透镜**的配对,并按**风险**而非行数决定面板规模:
   是否碰公共 API、金额与权限路径、是否伴随失败测试、你是否点名了这块区域。
4. 在不产生 commit 的前提下拍工作区树快照,创建唯一运行目录
   `<git-dir>/cross-review/runs/<run-id>/`(`run_state.py init`),记录完整的预检
   通过测试命令;除非传了 `--fix`,模式保持 `review-only`。
5. 建一个 Herdr tab,**每个评审者一个 pane**(或 L2 print 进程,或 L1 subagent),
   记录请求启动元数据并采集本次运行支持的运行期证据。`model_identity.py` 产生面板
   声明 —— `CROSS-MODEL VERIFIED`、`SAME-FAMILY` 或 `CROSS-MODEL UNVERIFIED` ——
   以及 `REVIEWER FAMILIES: N`,`run_state.py record-model-identity` 把它存入状态。
6. 每个评审者把原始 Markdown 写到
   `<git-dir>/cross-review/runs/<run-id>/round-<N>/<axis>-<lens>.md`,文件开头带
   `AXIS`/`LENS` 头。主控逐份导入并原样保留字节,把 Observation 归到主控签发的
   **Finding** ID,并为每个 `(Finding, axis)` 记录一条 **Ruling**:接受、驳回或延后。
   位置只是证据和聚类提示,绝不是身份;同一行两个缺陷保持两条 Finding,移动行号的
   同一缺陷保留 ID。缺失、畸形或超时的报告记为覆盖不完整,绝不写成 `No findings.`。
7. review-only 导出报告后停止。`--fix` 会展示已接受 Finding ID 并让用户明确勾选;
   `run_state.py authorize` 记录 Finding ID、精确路径和意图。只有授权路径才改。
   每次修改后重新拍快照,主控用快照证据确认 `OPEN` / `PARTIAL` / `NOT_FIXED` /
   `FIXED` Resolution;评审者声称 FIXED 只是 Observation。下一轮**只审两个快照之间
   的增量**,任务包携带主控签发的 Finding ID 与先前状态。某一轮零新接受就收敛结束;
   3 轮上限只是兜底,撞上了会**明说没收敛**。
8. **任何代码改动结束后都需要独立的 Integration Gate**,在增量收敛之后运行。它
   不是 Round 也不是 Axis:检查累积 `git diff BASE FINAL_SNAP`,核对主控确认的
   Resolution,运行完整预检通过的测试命令(定向测试不能替代它),并使用一个
   最好全新的 `Skeptic@Correctness` 评审者,披露 `FRESHNESS: FRESH` 或 `REUSED`。
   结果是 `PASS`、`FAIL`、`INCOMPLETE` 或 `NOT RUN`;之后任何代码改动都会让旧
   `PASS` 失效,而且 `PASS` 绝不隐藏仍为 `OPEN` 的已接受 Finding。

**全程不产生 commit**:基线是借临时索引拍出的树快照,所以脏工作区也能审,
`git log` 一动不动。运行状态、原始报告和生成报告都在 `.git/` 内部,不会出现在
`git status` 里。辅助命令重复调用是幂等的,状态写入是原子的。

### 轴与透镜

**轴**回答"拿什么当标准",**透镜**回答"怎么挑战"。每个评审者各拿一个。

| 轴 | 追问什么 |
|---|---|
| **正确性** | 改动是否做到它声称的事,且没弄坏别的? |
| **Spec 保真度** | 是否做全了 spec 要求的,且没多做? |
| **编码标准** | 是否遵守仓库文档化的标准与 smell 基线? |

| 透镜 | 挑战什么 |
|---|---|
| **Skeptic** | 正确性与完整性 —— 什么会崩、什么没处理、什么被当成了已证事实 |
| **Architect** | 结构适配性 —— 设计是否服务于目标、耦合点在哪、规模上来先坏哪 |
| **Minimalist** | 必要性与复杂度 —— 什么可以删、什么在解决还没遇到的问题、最简路径是什么 |

### 传输阶梯

协议在每一级都一样,变的只是评审进程怎么起。

| 级别 | 何时 | 是什么 |
|---|---|---|
| **L3** | 在 Herdr 里 | 可见的 pane —— 可中途 steer、事后可追问 |
| **L2** | 装了跨模型 CLI | print 模式(`codex exec`、`opencode run`、`claude -p`),便宜 |
| **L1** | 两者都没有 | 同 harness 的 subagent;没有本次运行的实际证据时是 `CROSS-MODEL UNVERIFIED`,只有实际同家系才是 `SAME-FAMILY` |

模型身份始终需要本次运行的运行期证据。CLI 名称、请求的 `--model`、默认配置、
模型目录、OSC 标题/状态、名称前缀都**不能**证明实际身份或家系。身份未知不会阻塞
本地评审,只是如实声明。当前支持的捕获格式覆盖 OpenCode run/session JSON 与
Codex exec/session JSONL;其余 L2 格式和 L3 屏幕/状态路径保持
`CROSS-MODEL UNVERIFIED`,直到真实探针建立解析格式。

CI 评审门禁、PR 发布器和依赖特定工作流的传输方式**不在范围内**。这是本地、有人
参与的工具;L2 存在是因为它是便宜的本地路径。本仓库自己的 validate 工作流只测试
工具箱脚本、fixture 与契约。

### 支持的 agent

`skills/cross-review/references/agents.md` 是注册表:每个 agent 怎么启动、是否上报
状态、怎么接收提示词、启动期会弹什么框,以及哪种捕获的运行期证据能证明其实际模型
身份。Claude Code、Codex、opencode 是**已验证**条目;`dsh-tui`、`dsh`、`pi`
是未验证条目。

每个 agent 需要自己的 herdr-core 模板,因为模板同时承载**只读契约**和该 agent 的
**启动行**。

### 评估

仓库内的 `evaluation/` 故意放在 `skills/` 之外,`npx` 不会安装它。它有十二个隔离
用例,每个只向评审者暴露允许输入,验证脚本、预期修复和冻结隐藏 oracle 留在评测侧,
绝不进入 scratch 仓库或任务包;评审基于真实的 BASE/SNAP 双对象 diff。独立评分器只在
主控 Ruling 完成后读取 run JSON,并要求所有声明 required axes 的完整覆盖。主比较固定
主控、意图、范围、任务包、轴/透镜和面板大小,只改评审者家系;same-family 与
cross-model 面板等人数,单评审者另作成本基线,至少三轮保留逐轮方差与模型来源。没有
已认证真实 CLI 时,实时基线状态是带真实原因的 `NOT RUN`,绝不伪造。详见
[`evaluation/README.md`](evaluation/README.md)。

## 安全阀

以下情况,skill 会停下来报告而不是继续派单:

- 仓库自己的规则**互相矛盾**。评审者读规则的方式和规则坏掉的方式是一样的,所以这是
  主控的活。
- L3 下 `check-templates.sh` 报告模板过期。要重装或先询问是否覆盖本地改过的模板。
- 完整的预检通过测试命令跑不起来。有代码改动时,Integration Gate 就是
  `INCOMPLETE`,绝不用定向测试替代。
- 评审报告里出现了**任何命令都没产生过的数字**。主控在照做之前会重新推导每个数字。

模型身份未知、或已知同家系都不会阻塞本地评审:报告分别声明
`CROSS-MODEL UNVERIFIED` 或 `SAME-FAMILY`,不隐藏。skill 在 review-only 模式、
显式勾选之前、或 Fix Authorization 之外绝不修改被评审代码。

skill **绝不**关闭、kill 或删除评审者的终端和 tab —— 留给你手动关,保持 transcript
可读。唯一例外是清掉启动弹框后**从未送达任务**的启动
(`first_message.sent: false`):它没有评审过程可保留,可以丢弃后重新启动。

## 仓库结构

```text
.
├── skills/
│   ├── cross-review/
│   │   ├── SKILL.md                 # name: cross-review;主控协议
│   │   ├── references/
│   │   │   ├── axes.md              # 正确性 / Spec / 编码标准 + smells
│   │   │   ├── finding-format.md    # 所有评审者遵守的 finding 契约
│   │   │   ├── lenses.md            # Skeptic / Architect / Minimalist
│   │   │   ├── spec-sources.md      # 六层 spec 来源阶梯
│   │   │   ├── agents.md            # agent 注册表、摩擦、证据
│   │   │   ├── model-identity.md    # 请求/实际身份规则
│   │   │   ├── model-families.json  # 版本化精确 provider/model 家系表
│   │   │   ├── task-packet.md       # 独立评审任务包 + Gate 任务包
│   │   │   └── troubleshooting.md   # 实测踩坑集
│   │   ├── commands/cross-review.md # 斜杠命令
│   │   ├── templates/               # herdr-core 评审者模板
│   │   ├── examples/                # 实测会话(带历史标注)
│   │   └── scripts/                 # 快照、安装、校验、run_state、model_identity
├── evaluation/                      # 仓库专用隐藏 oracle 评估
├── tests/                           # 确定性 fixture 与辅助测试
├── docs/
│   ├── specs/trusted-cross-review.md # 受信任协议规范
│   ├── adr/0001-separate-findings-from-observations.md
│   ├── design.md                    # 决策与当前状态
│   └── agents/                      # tracker、triage labels、domain 布局
├── GLOSSARY.md                      # 领域词汇表
├── AGENTS.md                        # 仓库规则(CLAUDE.md 引用它)
├── .github/workflows/validate.yml   # 确定性仓库校验
├── README.zh-CN.md
├── LICENSE
└── README.md
```

## 许可证

MIT。见 [LICENSE](LICENSE)。
