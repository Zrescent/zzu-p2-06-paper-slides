---
name: paper-to-academic-slides
description: 将真实论文全文转成可追溯、原生可编辑的学术 PPT。触发条件是用户要求"论文转 PPT/学术汇报 PPT/把某篇论文做成 slides/答辩 PPT/基于论文出演示稿"，或题目要求按指定听众、时长、页数从论文产出原生 PPTX 并附逐页证据与预览。必须读取论文全文（PDF 文本、版面、页码，必要时渲染/OCR 核对图表与图注），区分本文贡献、已有工作与局限，每页绑定主张、证据位置、图表来源、讲解备注与转场，并检查图号错配、误引他人成果与过度结论。仅做"论文→演示稿"及对既有 deck 的适配编辑；不用于普通商业简报、无来源论文的纯美化，也不代替论文正文写作。
---

# 论文转学术 PPT（可追溯、原生可编辑）

把一篇**真实论文**转成能在答辩/汇报中直接使用的原生 PPTX。核心交付不是"好看的页面"，而是**每一页都能回到论文的具体页码、段落、图表**，并且明确区分**本文贡献、已有工作、局限**。

## 1. 何时使用 / 何时不用

**使用**：任务描述要求从论文产出 slides/PPT，或出现"按听众、时长、页数""逐页证据与备注""图号/贡献核验""生成 PPTX 并附 PDF/PNG 预览"等词。
**不用**：纯商业简报、无来源材料的模板美化、海报/封面设计、论文正文写作或文献综述本身。

## 2. 输入发现（先读真实材料，不凭标签补造）

以题目给的运行环境为准（正式评测为 `/input`、`/app/work`、`/app/output`；本机联调为当前目录）：

1. 读 `/input/case.json`（或等价 case 文件），记录 `case_id` 与 **`output_contract` 全部字段**。逐个解析契约项：听众、时长、页数、语言、版面比例、模板路径、是否"从已有 deck 适配"等约束。**不凭题名或预设文件名补内容。**
2. 读 `/input/task.md`，提取对产出和证据的具体要求。
3. 找到论文与附件：`case.json` 中的 `paper`/`input_pdf`/`files` 字段，或 `/input/materials` 下的 PDF；模板 PPTX、起始 deck、数据文件同理。**缺失时进入 §6 失败分支，不得编造。**
4. 列出一张检查表（写到工作区）：原始材料清单、编辑范围、禁止改动项、目标格式、听众/时长/页数。

## 3. 执行顺序（按步骤走，每步产物落到 `/app/work`）

变量约定：`$SKILL` = 本 SKILL.md 所在目录（`/skills/weekly-skill`）；`$WORK` = `/app/work`；`$OUT` = `/app/output`。脚本均为 `python $SKILL/scripts/<name>.py`。缺依赖先 `python -m pip install -r $SKILL/scripts/requirements.txt`。

### 步骤 A. 解析论文，建立证据层（确定性）
```bash
python $SKILL/scripts/parse_paper.py <paper.pdf> $WORK/extract --dpi 150
```
产物：`extract/paper_text.txt`（逐页文本，含 `===== PAGE n =====`）、`extract/extraction.json`（页码/文本块/内嵌图/图注 `figure_captions`/章节 `sections`/正文引用 `inline_figure_refs`）、`extract/pages/page_XXX.png`（版面渲染）、`extract/figures/`（内嵌图）。
- 读 `paper_text.txt` 与渲染图核对**章节、图注、页码、单位**。文字层缺失或图内文字看不清时，用 `extract/pages/page_XXX.png` 人工核对（必要时对图注/坐标轴做 OCR，记录在 `extraction.json` 之外自己的核对笔记里）。
- **图号核对**：把正文里每个 `inline_figure_refs` 的 `label` 与 `figure_captions` 的 `label` 对一遍；正文引用了但无图注、或图注编号重复/跳号，记入 `checks/figure_issues.txt`。

### 步骤 B. 区分贡献 / 已有工作 / 局限（这是科学判断，不是脚本）
在笔记里显式写下三类清单，每条都带证据锚点（页码+原句摘录）：
- **本文贡献 contributions**：本文提出/完成的新方法、新结果、新结论；
- **已有工作 prior_work**：引言/相关工作里引用他人的结论、基准、公开数据集；
- **局限 limitations**：论文自己声明的样本、方法、泛化限制。

规则：凡源于他人/背景的一律标 `prior` 或 `mixed`，不得在下游 slides 里写成本文成果；凡本文结果被绝对化（"证明/首次/彻底/完全"）且原文未如此表述，标 `over_conclusion_risk`。

### 步骤 C. 确定信息骨架（受听众/时长/页数约束）
按顺序组织：问题(problem)→方法(method)→关键结果(results)→边界(limitation)→结论/要点。页数怎么分配由**指定页数**和结果数量共同决定，不堆砌；每页只承载一个可核对的主张。
- 需要重绘数据的图：从论文**数据表或正文数值**抽数，写一个 `chart_spec_*.json`（见下），用 `redraw_chart.py` 生成，来源字段写入行列。**保留原图**：用 `parse_paper` 产出的页码渲染或内嵌图裁剪，**绝不重画、不冒充自己的图**，并标 `reuse_original`。
- 需要适配既有 deck 时：`python $SKILL/scripts/read_deck.py <start.pptx> $WORK/start_deck.json` 读原稿，只改被要求改的部分，保留未改内容，并在变更记录里写明前后差异。

### 步骤 D. 写出 `deck_manifest.json`（单源事实，供脚本渲染）
写入 `$WORK/deck_manifest.json`。`meta` 与每个 slide 都要填：

```json
{
  "meta": {
    "case_id": "...", "paper_title": "...", "audience": "...",
    "duration_min": 15, "page_count": 10, "language": "zh",
    "aspect": "16:9", "font_latin": "Arial",
    "font_cjk": "Microsoft YaHei",
    "changes": [{"version": 1, "reason": "initial", "description": "..."}],
    "sources": {"paper": "...", "extraction": "$WORK/extract/extraction.json",
                "template": "..."}
  },
  "provenance": {
    "contributions": [{"statement": "...", "evidence": {"page": 3, "anchor": "原文摘录"}}],
    "prior_work":    [{"statement": "...", "evidence": {"page": 1, "anchor": "原文摘录"}}],
    "limitations":   [{"statement": "...", "evidence": {"page": 9, "anchor": "原文摘录"}}]
  },
  "slides": [
    {
      "id": 1, "role": "problem", "title": "...", "claim": "一句话主张",
      "evidence": {"page": 2, "section": "Introduction", "anchor": "原句摘录"},
      "bullets": ["要点1", "要点2"],
      "figures": [
        {"kind": "reuse_original", "label": "Fig2", "page": 5,
         "image_path": "/app/work/crops/fig2.png", "caption": "原图 Fig 2，未修改"},
        {"kind": "redraw", "label": "R1", "data_source": "Table 1 第2行",
         "units": "μM", "image_path": "/app/work/redraw_r1.png", "caption": "重绘自 Table 1"}
      ],
      "notes": "讲解备注（演讲者口吻）",
      "transition": "由此问题转入方法……",
      "attribution": "prior", "flags": []
    }
  ]
}
```

字段约定（`validate_manifest.py` 会强校验）：`claim`、`evidence.page`、`evidence.anchor`、`notes`、`transition`、`attribution`、`role`、`title` 均必填。`role` 取值：`title|section|problem|method|results|limitation|conclusion|takeaway`。`figures` 中 `reuse_original` 需 `label/page/image_path`；`redraw` 需 `data_source/units/image_path`。

### 步骤 E. 校验、构建、渲染（顺序执行，失败即停并修复）
```bash
python $SKILL/scripts/validate_manifest.py $WORK/deck_manifest.json $WORK/validation.json \
    --extraction $WORK/extract/extraction.json --case /input/case.json
python $SKILL/scripts/build_deck.py $WORK/deck_manifest.json $WORK/deck.pptx \
    --template <模板.pptx 可选> --workdir $WORK
python $SKILL/scripts/render_check.py $WORK/deck.pptx $WORK/render --dpi 120
```
- **先通过校验再构建**；校验报错（图号错配、章程页数不符、字段缺失、页码越界等）必须回改 manifest，不许跳过。
- 构建后必须看 `$WORK/render/pages/*.png` 实图，复查：文本溢出/遮挡、字体方框、图与图注对应、继承关系（模板版式是否真的套用，而非整页压图）。发现问题回改 manifest/抽数后重新走 E。
- 重绘脚本：`python $SKILL/scripts/redraw_chart.py $WORK/chart_spec_1.json $WORK/redraw_r1`，输出 `redraw_r1.png` 与 `redraw_r1.svg`。
- `render_check.py` 在无 LibreOffice 且非 Windows 时会明确失败（见 §6），不要伪造预览。

### 步骤 F. 交付到 `/app/output` 并写 `result.json`
把 `deck.pptx`、`render/preview.pdf`、`render/pages/*.png`（PNG 预览）、`validation.json`、`deck_manifest.json` 复制到 `$OUT`；附加逐页证据表（见下）。
```bash
python $SKILL/scripts/make_result.py --case /input/case.json \
    --manifest $WORK/deck_manifest.json --validation $WORK/validation.json \
    --render $WORK/render/render_report.json --out-dir $OUT \
    --result $OUT/result.json --status complete --evidence-dir $OUT/evidence
```
`result.json` **必须保留原始 `case_id` 和 `output_contract` 全字段**（脚本深拷贝不做删改），并含：状态、交付物清单（实际存在的相对路径）、来源定位、不确定项、局限与变更记录。
- 逐页证据表：`python $SKILL/scripts/evidence_md.py $WORK/deck_manifest.json $OUT/evidence/per_page_evidence.md`，生成"页号 | 主张 | 证据(页码/句) | 图来源 | 备注 | 转场"，与 `deck_manifest.json` 一致，方便独立复核。

## 4. 关键正确性规则（先消科学硬伤）

1. **贡献/已有/局限分离**：背景页 `attribution` 不得写成 `own`；结果页不得把他人结果写成本文成果。原文引用他人结论务必在页面标注其来源。
2. **图号核对**：正文引用与图注编号必须一致；发现图号错配或缺图注时停止构建，先修正再继续。
3. **原图引用 vs 可重绘数据分开**：`reuse_original`（原图，不改色不改值）与 `redraw`（从论文数据表/正文重绘，`data_source` 指到行/列）在 manifest 中分字段，二者不混用。
4. **单位与量级**：结果页数值必须带论文原单位与量级；重绘图轴标签与单位来自论文。
5. **结论强度**：只按论文原文强度表述。原文是"提升了 X% 的趋势/相关"就不写"证明因果"；绝对化措辞（prove/证明/首次/彻底/完全…）由校验器标出，必须弱化或加边界说明。
6. **原生可编辑**：交给脚本构建或手工修改后必须是可编辑文字/形状/图片占位，**不把整页压成截图**；模板占位符优先复用。

## 5. 脚本接口速查

| 脚本 | 输入 | 输出 | 失败信号 |
|---|---|---|---|
| `scripts/parse_paper.py` | `<pdf> <out> [--dpi]` | `paper_text.txt`, `extraction.json`, `pages/`, `figures/` | 非 0 |
| `scripts/read_deck.py` | `<pptx> <out.json>` | 原 deck 结构 JSON | 非 0 |
| `scripts/redraw_chart.py` | `<spec.json> <prefix>` | `<prefix>.png/.svg` | 非 0 |
| `scripts/validate_manifest.py` | `<manifest> <report> [--extraction][--case]` | 校验报告 | 存在硬错误时非 0 |
| `scripts/build_deck.py` | `<manifest> <out.pptx> [--template][--workdir]` | 原生 PPTX | 非 0 |
| `scripts/render_check.py` | `<pptx> <out> [--dpi]` | `preview.pdf`, `pages/`, `render_report.json` | 渲染失败非 0 |
| `scripts/evidence_md.py` | `<manifest> <out.md>` | 逐页证据 Markdown 表 | 非 0 |
| `scripts/make_result.py` | `--case ... --manifest ... --result ...` | `result.json` | 非 0 |

每个脚本 `-h` 有完整说明；退出码非 0 即失败，调用方必须停下排查，不要自动重试同一策略两次以上。

## 6. 失败分支与诚实状态

- **论文/材料缺失**：不生成 deck，`result.json` `status="failed"`，在 `uncertainty` 写明缺什么，输出空壳清单。**不补造科学数据。**
- **页码/图号/契约冲突**：保留冲突证据，`status="partial"`，写清哪个字段冲突和保留的限定词、哪些页已完成。
- **无法判定（如 OCR 不清、图内文字读不出）**：标 `uncertainty`，对应 slide 证据锚点写"待人工确认"，不硬下结论。
- **渲染工具缺失（无 LibreOffice、非 Windows）**：交付 PPTX 与 manifest/证据，预览步骤记 `status="partial"` 并说明缺少渲染器；不要用文字冒充预览。
- **两次同一策略失败**：换策略（如 PyMuPDF→pdftotext；soffice→COM），仍失败则以"已做静态检查 + 未验证项"交付，绝不伪造。

## 7. 自查清单（交付前逐项过）

- [ ] 每页都能溯到论文页码+原句；贡献/已有/局限无错归属；
- [ ] 图号与图注一致，原图与重绘分开，重绘有 data_source+units；
- [ ] 页数、听众、时长与 `output_contract` 一致；
- [ ] `deck.pptx` 可编辑、非整页截图；模板版式真实套用；字体无中方框；
- [ ] `preview.pdf` 与 `pages/*.png` 为真实渲染，页数与 deck 一致；
- [ ] `result.json` 保留 `case_id`+`output_contract` 全字段，状态/来源/不确定/变更齐全；
- [ ] 无证据的强结论已弱化或标注。

诚实汇报：只报告实际产出的文件与验证；没有对照就写"未做对照"，不编造得分、提速或白板数据。