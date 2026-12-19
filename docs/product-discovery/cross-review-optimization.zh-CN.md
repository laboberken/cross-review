# cross-review 优化机会脑暴

日期：2026-12-19  
范围：当前仓库中的 `cross-review` skill，不扩展到 CI 或 PR 评论机器人。  
方法：从产品负责人、产品设计师、软件工程师三个视角，各提出 5 个具体机会，再按核心价值、验证速度和差异化潜力排序。

## 一句话结论

下一阶段不应优先增加 reviewer 数量或新的 lens，而应补齐五件事：**效果可衡量、模型身份可验证、修复动作可授权、增量复审有最终整体闸门、finding 可稳定追踪**。

现有设计已经很好地解决了“如何组织一场跨模型评审”；下一步更值得回答的是：

1. 跨模型评审究竟比同模型评审好多少？
2. 用户能否确认实际运行的模型，而不只是启动的 CLI？
3. 用户只要评审时，工具能否保证不自动改代码？
4. 只复审 delta 后，谁来检查修复与原始改动之间的交互？
5. 同一个缺陷跨轮次、跨报告后，能否被可靠识别和追踪？

## 当前资产与约束

### 已经很强的部分

- **清晰的领域模型**：Controller、Reviewer、Axis、Lens、Round、Baseline、Delta 分工明确。
- **跨模型而非仅跨进程**：核心价值不是角色扮演，而是减少同源盲区。
- **Axis-first 裁决**：Correctness、Spec、Standards 不被压缩成一个分数。
- **按风险配置 panel**：避免用 Cartesian product 堆成本。
- **增量复审**：复用 reviewer，只检查 delta，并跟踪 FIXED / NOT FIXED / PARTIAL。
- **传输故障经验丰富**：registry、preflight、template 校验和 troubleshooting 都来自实测。
- **过程保障较扎实**：临时 index 快照、不提交 baseline、产物放在 `.git/` 内。

### 本次建议继续遵守的非目标

- 不增加 CI gate、`--ci` 或 PR-comment publisher。
- 不把 3 axes × 3 lenses 展开成 9 个 reviewer。
- 不引入跨 axis 总评分或单一“赢家”。
- 不把同模型降级包装成完整跨模型评审。
- 不用更多 prompt 文本替代可执行验证。

## 目标用户与核心任务

**目标用户**：已经使用 coding agent 开发，希望对重要改动获得独立第二意见的个人开发者和小团队。

**核心任务**：

> 在不意外改变工作区、不浪费过多模型成本的前提下，发现单模型评审容易遗漏的真实缺陷，并清楚知道哪些结论已验证、哪些风险仍残留。

**主要痛点**：评审质量不可量化、实际模型身份不透明、自动修复越权风险、长流程状态脆弱、报告难以持续追踪。

**期望结果**：更高的有效缺陷检出率、更低的误报率、可解释的成本、可授权的修复、可复现的评审记录。

---

## 产品负责人视角：市场匹配、价值与差异化

### PM1. 建立 Cross-Review Eval：跨模型价值基准

建立一个小型、可重复运行的评审基准集，而不是只依赖单个订单模块案例。

- 12–20 个真实或植入缺陷 diff，覆盖边界条件、并发、权限、资金、API 兼容、spec 遗漏和无关改动。
- 同时放入 clean diff 和“看似可疑但正确”的负样本，测量误报。
- 对比同模型单审、同模型多角色、跨模型单审、跨模型 panel。
- 指标包括 accepted-findings recall、accepted precision、false-positive rate、修复后回归率、耗时和成本。
- 作为人工或定期实验运行，不把模型输出变成脆弱的每次 CI 断言。

**价值**：把“跨模型更好”从合理假设和单例证据，升级为可比较的产品证据。

### PM2. 输出可信度与覆盖度报告，而不只输出 PASS/FAIL

在最终报告中增加一层证据状态：

- `EXECUTED`：有实际命令和输出支持。
- `CODE-DERIVED`：可从代码路径推导，但没有执行复现。
- `UNVERIFIED`：环境或测试缺失，结论未验证。
- 按 axis 展示已覆盖范围、未覆盖范围、测试缺口和残余风险。
- 区分“没有发现问题”和“没有能力检查”。

**价值**：减少 `PASS` 带来的虚假确定性，让跨模型报告更适合高风险改动。

### PM3. 用风险策略包替代静态 panel 默认组合

保留现有三轴三镜头，但为特定风险提供轻量检查策略：

- money：舍入、精度、币种、退款、幂等。
- auth/permissions：认证与授权差异、越权路径、fail-open。
- concurrency：竞态、重试、取消、顺序假设。
- public API：兼容性、错误契约、调用方迁移。
- data migration：前后兼容、回滚、部分完成状态。

策略包只改变提问和测试重点；只有信号足够强时才增加 reviewer。

**价值**：比“一律三人 panel”更能提升高风险场景的有效检出率，也更易形成领域差异化。

### PM4. 增加预算、时限与自适应停止策略

在现有 `--quick` 之外增加可理解的预算控制：

- 开始前显示预计 reviewer 数、轮次上限、传输方式和可用模型。
- 支持最大 reviewer 数、最大等待时间和最大轮次。
- 超时 reviewer 标记为 `INCOMPLETE`，不能静默当作 `No findings.`。
- 连续无新增 accepted finding 时收敛；高风险未覆盖项阻止“完全通过”的措辞。

**价值**：让用户能在质量、时间和成本之间做显式权衡。

### PM5. 提供本地评审价值回顾

基于本地历史产物生成周期性摘要：

- 提出、接受、拒绝、延期的 finding 数。
- 哪类 axis / lens / model 最常贡献被接受的缺陷。
- 哪些 accepted finding 在后续轮次仍未修复。
- 哪些误报模式反复出现。
- 平均轮次、耗时和可选成本数据。

**价值**：帮助用户判断跨模型评审是否值得其成本，并反过来优化 panel 选择；不需要上传代码或建立团队平台。

---

## 产品设计师视角：体验、引导与控制感

### DX1. 分离“评审模式”和“修复模式”，默认不自动改代码

提供两个明确模式：

- `review-only`：只产出 finding 和裁决，不修改受审代码。
- `review-fix`：列出建议修复项，经用户选择后再修改并进入增量复审。

即使用户选择修复，也应先展示 finding、影响范围和拟修改文件；P2/P3 不应因为 reviewer 提出就自动扩大改动范围。

**价值**：符合“帮我 review”不等于“替我改代码”的自然预期，降低自动化越权感。

### DX2. 一键 Doctor + 首次运行引导

把安装、模板、CLI、模型、shell、测试命令、目录写权限检查收敛为一个 `doctor` 流程：

- 每条检查显示 OK / WARN / BLOCK。
- 对可安全修复的问题提供单步修复，对会覆盖用户模板的问题先确认。
- 提供基于当前仓库的 dry-run：展示 scope、baseline、panel 和 packet 摘要，但不启动计费 reviewer。
- 首次运行用一个小 diff 演示完整报告。

**价值**：把当前两步安装和大量前置知识变成可诊断的首次体验。

### DX3. 统一的运行进度与异常恢复界面

无论 L3/L2，都提供相同的控制器视图：

- 当前阶段：preflight / dispatch / collect / rule / fix / re-review。
- 每个 reviewer 的实际模型、axis/lens、运行状态、等待时长和报告位置。
- 明确区分 running、blocked、timeout、reported、incomplete。
- 支持只重试失败 reviewer、从最近完成阶段恢复、保留部分结果。

**价值**：用户不必理解多个终端和 transport 细节，也能知道评审是否仍在推进。

### DX4. Finding Inbox：裁决与授权分开

将 controller 的技术裁决和用户的修复决策分成两步：

1. Controller 对 finding 做 accept / reject / defer，并给出证据。
2. 用户在 accepted findings 中选择要修复的项目，或要求进一步解释、复现、 adjudicate。

支持按文件或缺陷查看，不改变 axis-first 的最终 verdict；只是增加一个操作队列。

**价值**：保留自动裁决效率，同时把代码修改权交还用户。

### DX5. 生成可阅读、可导出、可分享的报告

保留 `.git/cross-review/` 作为内部状态目录，同时允许显式导出一份 Markdown 报告：

- 顶部是 panel、实际模型、范围、完整性和预算摘要。
- 中部保留 axis-first verdict。
- 另设“待处理动作”列表，不跨 axis 重新计算结论。
- 每项 finding 显示证据状态、controller ruling、修复状态和残余风险。
- 默认不导出代码片段或敏感路径，导出前让用户选择位置。

**价值**：解决内部产物难发现、难归档、难分享的问题，同时不污染工作树。

---

## 软件工程师视角：协议、可靠性与平台能力

### ENG1. 验证实际模型身份，并强制执行 panel 多样性约束

CLI 名称不等于模型身份。每次 dispatch 应记录并验证：

- CLI 及版本。
- provider、model ID、可用的 variant。
- controller 的实际模型 family。
- reviewer 之间的模型 family 是否也不同。

优先在启动命令中显式指定模型；无法确认时标记 `model: UNKNOWN`，不能仅凭 `codex` 或 `opencode` 推断 family。多 reviewer 时，优先覆盖不同 family，而不是让同一 CLI 扮演所有角色。

**价值**：保护“跨模型”这一核心承诺，防止 CLI 默认模型变化后静默退化为同模型 panel。

### ENG2. 引入 Run Manifest：唯一运行 ID、状态机与可恢复执行

将当前 `round-1/` 目录升级为带唯一 run ID 的会话结构，并写入 manifest：

- run ID、原始 base、每轮 snapshot、精确 scope。
- intent/spec 来源、packet hash、项目规则版本。
- CLI/model/transport、dispatch 地址、开始/结束时间、状态。
- findings 路径、controller ruling、修复和下一轮关联。
- 每步幂等；崩溃后可从 manifest 恢复，不重复 dispatch 已完成 reviewer。

**价值**：同时解决并发运行互相覆盖、跨轮次不可复现、超时无法恢复和报告来源难审计的问题。

### ENG3. 为 Finding 增加稳定 ID、结构化数据和更可靠的去重键

保留人类可读 Markdown，同时生成结构化 sidecar：

- `finding_id`、axis、lens、severity、path/range、normalized summary。
- evidence、spec quote、reviewer/model、round、status。
- FIXED / NOT FIXED / PARTIAL 的状态迁移和对应 snapshot。
- controller ruling 与理由。

不要只按 `file:line` 去重：同一行可能有两个不同缺陷，同一缺陷也可能跨行或在修复后移动。可用“axis + 规范化原因 + 相关符号/范围”聚类，再由 controller 裁决；保留原始位置作为证据而非唯一身份。

**价值**：降低错误合并、重复修复和跨轮次状态丢失，也为 eval 和报告导出提供可靠数据。

### ENG4. 把 read-only 从 prompt 约束升级为隔离与事后证明

当前设计已承认 read-only contract 不是 sandbox。可分层加强：

- reviewer 在由 snapshot 物化的临时评审目录中运行，而不是直接操作用户工作树。
- 只允许 findings 目录持久写入；测试缓存放临时目录。
- L2 与 L3 使用一致的隔离目标，而不只依赖模板 allow-list。
- 每轮前后记录工作树和 index 指纹，发现非预期变化立即标记 contract breach。
- 无法提供强隔离时，在报告中明确降级为 `isolation: instruction-only`。

**价值**：让“不修改源码”从意图变成可检查的过程保障。

### ENG5. 增量收敛后增加一次最终整体集成闸门

delta-only 复审擅长检查修复本身，但可能漏掉修复与首轮改动、未变上下文之间的交互。因此：

- 最后一轮 delta 无 accepted finding 后，再检查 `ORIGINAL_BASE..FINAL_SNAP`。
- 运行完整相关测试，而不只运行本轮新增测试。
- 用一个轻量 reviewer 做 integration-only 检查，不重新展开完整 panel。
- 检查所有 accepted findings 的关闭状态，以及修复是否引入 spec creep。
- 最终 verdict 同时记录 `delta converged` 和 `integration checked`，两者不可互相替代。

**价值**：堵住“每个 delta 都干净，但累计结果有回归”的协议盲区。

---

## 优先级：Top 5

排序权重：核心价值交付 50%，验证速度 30%，差异化潜力 20%。以下顺序是建议实验顺序，不代表全部进入同一个大版本。

### 1. PM1 — Cross-Review Eval

**为什么优先**：它验证整个产品最核心的价值主张，并能指导后续 panel、lens 和模型选择；没有它，很容易继续增加流程复杂度，却不知道检出率是否提高。

**最小实验**：先用现有 orders fixture 扩展为 8 个 diff：4 个有缺陷、2 个 clean、2 个易误报。运行同模型与跨模型各至少 3 次，人工盲评 findings。

**成功信号**：能得到可重复的 accepted precision / recall 对比，并发现至少一个会改变默认 panel 策略的结果。

**关键假设**：跨模型带来的有效召回提升，大于其额外成本和误报；不同 defect 类别的收益可能明显不同。

### 2. ENG1 — 实际模型身份验证与多样性约束

**为什么优先**：这是核心品牌承诺的真实性检查，实现范围相对小，也能立即提升报告可信度。

**最小实验**：为三个已支持 CLI 增加模型探测或显式启动参数；故意让 reviewer 与 controller 同 family，确认报告和降级路径正确。

**成功信号**：报告中的每个 family 都有实际 CLI 输出或显式启动参数支撑；未知模型不会被猜测为跨模型。

**关键假设**：主流 CLI 能稳定指定或报告模型；若不能，用户愿意接受显式配置或 `UNKNOWN` 降级。

### 3. DX1 + DX4 — 评审与修复分离，修复前授权

**为什么优先**：直接降低使用风险和心理门槛，且不需要改变 reviewer 协议，适合快速验证。

**最小实验**：增加 `review-only` 流程和 accepted-findings 选择步骤；在一次真实改动中观察用户是否选择全部、部分或不修复。

**成功信号**：只请求评审时源码零变化；修复模式下，用户能明确选择范围，controller 不会自动处理未授权 finding。

**关键假设**：相当比例用户只想获得第二意见，不希望工具自动改代码；显式授权带来的额外点击是值得的。

### 4. ENG5 — 最终整体集成闸门

**为什么优先**：它直接保护正确性，能弥补增量协议的结构性盲区，而且只需一个轻量最终步骤，不需恢复全量多轮复审。

**最小实验**：构造两个分别正确的 delta，但合并后破坏首轮行为或彼此冲突；比较 delta-only 与最终全量检查。

**成功信号**：集成闸门能发现 delta-only 漏掉的交互回归，且额外耗时明显低于重新运行完整 panel。

**关键假设**：多轮修复中的交互回归发生频率足以值得一次轻量检查；完整测试在目标仓库中可运行。

### 5. ENG3 — 稳定 Finding ID、结构化记录与语义去重

**为什么优先**：它同时改善裁决、跨轮次修复、eval 统计和报告导出，是多个后续能力的共同基础，且可先用简单 schema 验证。

**最小实验**：用“同一行两个缺陷”和“同一缺陷修复后换行”两个案例测试去重与状态迁移。

**成功信号**：不同缺陷不会被位置合并，同一缺陷跨轮次不会重复计数；Markdown 输出仍保持现有可读性。

**关键假设**：规范化原因加代码上下文足以辅助聚类；controller 能可靠处理少量不确定合并，而不需要复杂相似度模型。

## 第二梯队

1. **ENG4 隔离与事后证明**：安全价值很高，但跨平台实现成本较大，可先增加工作树/index 指纹检查。
2. **ENG2 Run Manifest**：长期值得做；在只有串行单用户运行时，可先用唯一 run ID + 最小状态文件起步。
3. **DX2 Doctor + dry-run**：对拉新和安装转化很重要，适合在核心协议稳定后提前。
4. **PM2 证据状态与覆盖报告**：实现简单，可与 Finding schema 一起交付。
5. **PM3 风险策略包**：应等 Eval 数据指出哪些场景最需要加强，避免凭直觉膨胀 prompt。
6. **PM4 预算控制 / DX3 进度恢复**：依赖统一运行状态，可在 manifest 后实现。
7. **PM5 价值回顾 / DX5 报告导出**：有结构化历史后成本更低、价值更可靠。

## 建议的最小发布切片

避免一次实现完整平台，建议按以下顺序小步交付：

1. **协议正确性**：实际模型记录、`review-only`、最终集成闸门。
2. **数据基础**：finding ID + JSON sidecar + 唯一 run ID。
3. **价值验证**：小型 eval，发布带样本和方法限制的结果。
4. **体验提升**：doctor、dry-run、选择性修复和报告导出。
5. **可靠性提升**：manifest 状态机、恢复、隔离。

每一步都应能独立证明价值，而不是为后续大重构先搭框架。

## 可立即修正的一致性问题（不计入 15 个产品想法）

这些是当前阅读中直接可见的小问题，适合单独快速修复：

1. **同模型降级的行为不一致**：`README.md` 的 Safety valves 写成没有跨模型 reviewer 会停止；`SKILL.md` §0 则要求让用户决定且不要拒绝运行。应统一。
2. **terminal 生命周期规则冲突**：`SKILL.md` §4 在启动对话框恢复中要求 `hc kill` / `hc rm`，Never 列表却写“Never close, kill, or remove”。应明确唯一例外及其前置条件。
3. **tree 与 commit、diff 参数表述不一致**：`SKILL.md` §1 使用 `git diff "$BASE" "$SNAP"`；`task-packet.md` 示例却写 base 是 commit，并只展示 `git diff <BASELINE_SHA>`。应统一为两个显式对象，并区分 BASE commit 与 SNAP tree。
4. **packet 成分数量不一致**：`task-packet.md` 写 five ingredients，`lenses.md` 写 six ingredients，实际内容接近但计数和顺序不同。
5. **历史文档仍呈现旧拓扑**：`docs/design.md` 的 Current state 仍说 `review-agent` 提供 contract，虽有后文 amendment，但开头容易误导新读者。
6. **双模型示例开头过度概括**：`panel-two-models.md` 开头说两者都发现对方遗漏的缺陷，但表格和 README 显示该次是 Claude 发现两个 Codex 遗漏，反向为零。应保留实测边界。

## 最终建议

如果只能先做三件事：

1. **用 Eval 证明跨模型到底在哪些缺陷上更有价值。**
2. **记录实际模型身份，防止“跨 CLI、同模型”的静默降级。**
3. **把评审与修复分开，并在增量收敛后做一次整体集成检查。**

这三项分别强化产品的**价值真实性、核心承诺和用户信任**，比继续扩展角色或传输方式更值得优先投入。
