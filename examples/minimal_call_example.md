# 最小调用示例（示意，标明为示例，不冒充正式案例结果）

以下路径为**运行约定**；本机联调可替换为本地路径。示意输入是自造的小论文（见 06-paper-slides 下同级 `checks/`，非正式案例）。

## 输入（/input）

`case.json`
```json
{
  "case_id": "demo-001",
  "paper": "/input/materials/demo_paper.pdf",
  "template": "/input/materials/academic_template.pptx",
  "output_contract": {
    "audience": "实验室组会",
    "duration_min": 8,
    "page_count": 7,
    "language": "zh",
    "format": ["pptx", "pdf", "png"]
  }
}
```

`task.md`
```text
把 demo_paper.pdf 转成 7 页学术汇报 PPT：区分本文贡献、已有工作与局限，
每页给出主张、证据页码、图来源、讲解备注与转场；交付原生 PPTX 与 PDF/PNG 预览。
（示意任务，非正式案例）
```

## 调用（在 /app/work 内执行）

```bash
SKILL=/skills/weekly-skill
python -m pip install -r $SKILL/scripts/requirements.txt   # 缺依赖时

# A 解析
python $SKILL/scripts/parse_paper.py /input/materials/demo_paper.pdf extract --dpi 150

# B/C 读论文与渲染页 -> 产出 deck_manifest.json（示意，agent 根据论文填写）
# D 写入 extract/../deck_manifest.json

# E 校验+构建+渲染
python $SKILL/scripts/validate_manifest.py deck_manifest.json validation.json \
    --extraction extract/extraction.json --case /input/case.json
python $SKILL/scripts/build_deck.py deck_manifest.json deck.pptx \
    --template /input/materials/academic_template.pptx --workdir $PWD
python $SKILL/scripts/render_check.py deck.pptx render --dpi 120

# F 交付
mkdir -p /app/output/evidence
cp deck.pptx /app/output/ && cp render/preview.pdf /app/output/ && cp render/pages/*.png /app/output/
python $SKILL/scripts/make_result.py --case /input/case.json \
    --manifest deck_manifest.json --validation validation.json \
    --render render/render_report.json --out-dir /app/output \
    --result /app/output/result.json --status complete
```

## 示意输出

`/app/output/deck.pptx`：7 页原生可编辑幻灯片（文字可选、图可换、含演讲备注）。
`/app/output/preview.pdf`、`*.png`：真实渲染预览。
`/app/output/result.json`（示意片段）：
```json
{
  "case_id": "demo-001",
  "output_contract": {"audience": "实验室组会", "duration_min": 8, "page_count": 7, "language": "zh", "format": ["pptx", "pdf", "png"]},
  "status": "complete",
  "deliverables": ["deck.pptx", "preview.pdf", "validation.json", "deck_manifest.json"],
  "provenance": {"contributions": [{"statement": "…", "evidence": {"page": 3, "anchor": "We show …"}}], "prior_work": [], "limitations": [{"statement": "…", "evidence": {"page": 4, "anchor": "…"}}]},
  "sources": {"paper": "/input/materials/demo_paper.pdf"},
  "validation": {"ok": true, "errors": [], "warnings": []}
}
```

> 以上 `/app/output` 与 `/input` 路径为运行约定示意；`demo-001` 与 4 页论文是自测夹具，**不是正式案例结果**。