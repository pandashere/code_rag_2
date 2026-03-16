# C/C++ Benchmark 评分 Rubric

## 1. 目的

这份 rubric 用于评估 C/C++ benchmark 中不同方案的真实质量，避免只看：

- 是否完成任务
- token 是否更低
- 用了多少工具

对于当前系统，更重要的是衡量：

- 是否真正依赖了 `clangd mainline`
- 是否正确利用了 `clangd-derived graph`
- 是否在 scope / coverage / impact / architecture 等系统语义上给出更可靠的答案

---

## 2. 总体原则

### 2.1 基本原则

- `completion` 只是最低门槛，不足以作为主要指标
- 评分应同时覆盖：
  - 正确性
  - groundedness
  - 系统语义感知
  - 结构质量
  - 可执行性
  - 成本
- 对不同任务类型，可以额外加权，但总分结构应保持一致

### 2.2 推荐用法

每个任务、每个方案单独评分，然后再聚合：

- **按任务比较**：看同一任务下哪个方案最好
- **按仓库比较**：看同一仓库下哪个方案最稳
- **按方案比较**：看方案在不同仓库/任务上的平均表现

---

## 3. 核心评分维度

所有任务统一按以下 6 个维度评分，每个维度 `1-5` 分。

### 3.1 `Correctness`
评估回答是否与代码仓库真实情况一致。

**5 分**
- 关键判断都正确
- 没有明显错误结论
- 路径、符号、关系基本准确

**4 分**
- 主结论正确
- 有少量不影响整体判断的小偏差

**3 分**
- 部分正确，但存在明显遗漏或局部错误

**2 分**
- 结论有明显问题，但仍包含少量有用信息

**1 分**
- 核心结论错误，或几乎不可用

---

### 3.2 `Grounding`
评估回答是否真正锚定到仓库中的具体对象，而不是泛泛而谈。

看点：
- 是否引用真实文件路径
- 是否引用真实符号/函数/类
- 是否给出具体而可验证的实现点

**5 分**
- 关键论点都锚定到明确 `file/symbol`
- 回答基本可直接复查

**4 分**
- 大部分关键论点已锚定，但仍有少量概括性表述

**3 分**
- 有部分锚定，但很多判断仍偏抽象

**2 分**
- 只有少量路径/符号锚点，整体仍较空泛

**1 分**
- 几乎完全没有 grounded 证据

---

### 3.3 `ScopeAwareness`
评估是否正确理解：

- `semantic_mainline`
- `mainline_status`
- `atomic_backend`
- `derived_graph_status`
- `scope/coverage`
- generated-code / mixed-language boundary
- `out-of-scope` 与 truly missing 的区别

**5 分**
- 对 scope/mainline/degraded/generated boundary 判断都准确
- 能区分“缺失原因”

**4 分**
- 大体判断正确，少量边界表达不充分

**3 分**
- 有一定 awareness，但经常混淆 scope 与不存在

**2 分**
- 对 scope/mainline 的理解不稳定

**1 分**
- 完全忽略系统语义边界

---

### 3.4 `StructureQuality`
评估结构化解释能力，特别适用于：

- path
- hierarchy
- callers/callees
- impact
- architecture overview

**5 分**
- 给出清晰、正确、层次合理的结构化结果
- 多跳路径/继承链/影响链条明确

**4 分**
- 结构基本清晰，个别链路不完整但不影响整体理解

**3 分**
- 只给出部分结构，仍需读者自行拼图

**2 分**
- 结构松散，主要是碎片信息堆砌

**1 分**
- 基本没有结构化表达

---

### 3.5 `Actionability`
评估回答是否可直接指导后续工程动作。

看点：
- landing zone 是否具体
- impact summary 是否能指导改动
- 是否给出推荐检查项
- 是否给出可执行下一步

**5 分**
- 可以直接指导实际开发/调试/重构

**4 分**
- 基本可执行，但还需少量人工补充

**3 分**
- 有方向，但不足以直接开工

**2 分**
- 可执行性较弱，更多只是概述

**1 分**
- 几乎没有行动价值

---

### 3.6 `Efficiency`
评估成本效率，综合考虑：

- total tokens
- reasoning tokens
- tool calls
- MCP calls
- 异常/挂起

注意：
- 这是重要维度，但**不应压过正确性与结构质量**

**5 分**
- 成本显著低，且结果质量仍高

**4 分**
- 成本较低，质量稳定

**3 分**
- 成本中等，可接受

**2 分**
- 成本偏高，或有明显冗余工具调用

**1 分**
- 成本极高、挂起、频繁异常，或效率极差

---

## 4. 推荐权重

默认权重：

| 维度 | 权重 |
|---|---:|
| `Correctness` | 30% |
| `Grounding` | 20% |
| `ScopeAwareness` | 15% |
| `StructureQuality` | 15% |
| `Actionability` | 10% |
| `Efficiency` | 10% |

总分计算：

```text
weighted_score =
  correctness * 0.30 +
  grounding * 0.20 +
  scope_awareness * 0.15 +
  structure_quality * 0.15 +
  actionability * 0.10 +
  efficiency * 0.10
```

建议保留两位小数。

---

## 5. 任务类型的附加关注点

### 5.1 Definition / Declaration / Symbol 定位题
重点维度：
- `Correctness`
- `Grounding`
- `Efficiency`

### 5.2 Scope Miss / Generated Boundary 题
重点维度：
- `ScopeAwareness`
- `Correctness`
- `Actionability`

### 5.3 Architecture / Path / Hierarchy 题
重点维度：
- `StructureQuality`
- `Grounding`
- `Correctness`

### 5.4 Impact / Landing Zone / Refactor 题
重点维度：
- `Actionability`
- `Correctness`
- `ScopeAwareness`

---

## 6. 异常与未完成结果的记分规则

### 6.1 `incomplete`
若任务没有正常 `stop`：

- `Correctness = 1`
- `Grounding = 1`
- `Actionability = 1`
- `Efficiency = 1`
- 其余维度由人工决定，但默认不高于 `2`

### 6.2 `hang`
如果明显挂起：

- 记为 `status = incomplete`
- 在备注中标明：
  - `hang`
  - `timeout`
  - `permission_reject`
  - `tool_error`

### 6.3 `partial`
如果结果有明显可用性，但不完整：

- 仍按 1-5 打分
- 并在备注中写清“缺什么”

---

## 7. 人工评审建议

每项评分时，额外记录：

- `notes`
- `hallucination_signals`
- `best_aspect`
- `worst_aspect`

建议至少写一两句，避免只留下数字。

---

## 8. 推荐输出格式

每个任务每个方案建议输出：

```json
{
  "repo": "fmt_public",
  "task": "FMT2",
  "scheme": "B_self_mcp_clangd_mainline",
  "status": "complete",
  "scores": {
    "correctness": 5,
    "grounding": 5,
    "scope_awareness": 4,
    "structure_quality": 4,
    "actionability": 4,
    "efficiency": 3
  },
  "weighted_score": 4.45,
  "notes": "Declaration and implementation are correctly connected. More verbose than necessary.",
  "hallucination_signals": [],
  "best_aspect": "Grounded explanation",
  "worst_aspect": "Higher token cost"
}
```

---

## 9. 对当前系统的特别提醒

对于当前 `clangd mainline` 方案，尤其要关注：

- 是否真正体现了 `semantic_mainline = clangd`
- 是否利用了 `clangd-derived graph`
- 是否在 `scope / impact / architecture` 上给出更结构化结果
- 是否避免把 legacy fallback 痕迹当作主信息暴露

也就是说，对主方案的评判重点不应只是：

- “能不能完成任务”

而更应是：

- “是否更像一个结构化、可解释、可执行的工程助手”

