# MB-DSS: An LLM-Enabled Decision Support Mechanism for Make-or-Buy Decisions in ERP Environments

This repository contains the prototype implementation and the synthetic evaluation datasets of MB-DSS, a make-or-buy (M/B) decision support mechanism for ERP environments.

MB-DSS reads ERP-resident performance indicators for a selected part and returns an explainable M/B reassessment recommendation. The mechanism separates two layers with strictly different roles.

- A **deterministic rule layer** evaluates a KPI package through a decision tree with aerospace-derived thresholds and assigns one of four labels: `MAKE`, `BUY`, `NO-CHANGE`, `REVIEW`.
- A **large language model layer** converts the rule output package into a user-facing recommendation message under guardrails that forbid any change to the label.

The language model never assigns a decision label. Every label in every output is produced by the rule layer.

## Reference

This code and data accompany the following article.

> İ. A. Çağlayan and M. Saran, "MB-DSS: An LLM-Enabled Decision Support Mechanism for Make-or-Buy Decisions in ERP Environments," *Sakarya University Journal of Computer and Information Sciences*, 2026. doi: TBA

ORCID: İhsan Arda Çağlayan 0009-0005-8520-3257, Murat Saran 0000-0002-8652-3392.
Corresponding author: saran@cankaya.edu.tr

## Repository structure

```
mb-dss/
├── app.py             # Streamlit UI, part selection, output mode, AI button
├── datastore.py       # Data access layer, DataStore.from_excel(), field parsing and normalization
├── aggregation.py     # KPI aggregation, build_kpi_package()
├── rules.py           # Rule engine, RuleConfig, evaluate_rules()
├── pipeline.py        # Orchestration, RunConfig, run_mb_dss()
├── llm.py             # Prompt template, guardrails, OllamaHTTPBackend, format_rule_only()
├── logging_store.py   # JSONL run logging, append_jsonl()
├── evaluation_datasets/
│   ├── synthetic_dataset49.xlsx   # 49-case set, decision evaluation
│   └── synthetic_dataset7.xlsx    # 7-case set, explanation evaluation
├── data/              # Active case set, read at runtime as synthetic_dataset.xlsx
├── logs/              # Run traces, created at runtime
└── requirements.txt
```

The modules import each other by flat module name, so they must stay in the same directory.

## Pipeline

```
Part selection in the UI                        app.py
        │
        ▼
Data access and normalization                   datastore.py
        │
        ▼
KPI aggregation      build_kpi_package()   →    KPI package
        │
        ▼
Decision layer       evaluate_rules()      →    rule output package
        │                                       (decision_label, triggered_rules,
        │                                        evidence_cues, action_tags, missing_inputs)
        ▼
Explanation layer    generate_explanation() →   user-facing recommendation
        │            or format_rule_only() in rule-only mode
        ▼
Output panel + run log                          logging_store.py
```

## Requirements

- Python 3.10 or later
- [Ollama](https://ollama.com) running locally for the explanation layer

```bash
pip install -r requirements.txt
ollama pull gemma3:27b
```

The rule engine in `rules.py` uses only the Python standard library. The remaining dependencies serve the UI, the Excel reading and the HTTP call to Ollama.

## Running the prototype

`app.py` resolves its paths from the directory that holds it, so the repository runs from any location.

```python
BASE_DIR = Path(__file__).parent
DATASET_PATH = BASE_DIR / "data" / "synthetic_dataset.xlsx"
LOG_PATH = BASE_DIR / "logs" / "mbdss_runs.jsonl"
```

The prototype reads one active case set at a time. Copy the set you want to run from `evaluation_datasets/` into `data/` and rename it to `synthetic_dataset.xlsx`. The 49-case set reproduces the decision evaluation and the 7-case set reproduces the explanation evaluation. Both files carry the same schema, so only the file name has to match.

```bash
copy evaluation_datasets\synthetic_dataset49.xlsx data\synthetic_dataset.xlsx
ollama serve
streamlit run app.py
```

The left panel lists the parts available in the dataset and shows the part master record of the selected part. The output mode is selected above it. A single press of the AI button executes the full pipeline. The recommendation appears in the right panel and the rule output package is available in the expander below it. Every run is appended to the log file.

| Mode | Behaviour |
|---|---|
| `llm` | The rule output package is passed to the explanation layer and rendered as a natural language recommendation. |
| `rule_only` | The rule output package is formatted as plain text with no model call. This is the baseline condition used in the article. |

The decision label is identical in both modes, so any difference between the two originates in the explanation layer.

## Configuration

Thresholds live in the `RuleConfig` data class in `rules.py`.

| Field | Default | Meaning |
|---|---|---|
| `util_trigger_make` | 0.90 | Task center utilization trigger |
| `scrap_rate_avg_3p` | 0.02 | Scrap rate, 3-period average |
| `ncr_rate_avg_3p` | 0.05 | NCR rate, 3-period average |
| `trend_window` | 3 | Number of periods used for averages and trend checks |
| `lead_time_ratio` | 1.20 | Realized lead time over quoted lead time |
| `price_yoy` | 0.10 | Year-over-year unit price increase |
| `util_capacity_ok` | 1.00 | Capacity feasibility limit for required task centers |

Model settings live in `RunConfig` in `pipeline.py`. The article used `gemma3:27b`, which is the default in `RunConfig` and is also the model tag passed to `OllamaHTTPBackend` in `app.py`. Inference parameters were fixed across all reported runs.

| Parameter | Value |
|---|---|
| `temperature` | 0.1 |
| `top_p` | 1.0 |
| `max_tokens` | 800 |
| `seed` | 42 |
| `prompt_version` | v1 |

## Dataset

Both workbooks share the same ERP-like relational schema and the same generation logic. Tables are linked by `part_id`, `plan_id` and `task_center_no`.

### Tables

**Part_Master**

| Column | Type | Description |
|---|---|---|
| `part_id` | string | Part identifier |
| `current_make_buy` | string | Current M/B state, `MAKE` or `BUY` |
| `plan_id` | string or empty | Reference to a subcontract plan when one exists |

**Part_Production_Plan**

| Column | Type | Description |
|---|---|---|
| `part_id` | string | Part identifier |
| `required_task_centers` | JSON list | Task centers required by the routing |

**Task_Center**

| Column | Type | Description |
|---|---|---|
| `task_center_no` | string | Task center identifier |
| `utilization_pct` | number | Current utilization |

**Subcontract_Plan**

| Column | Type | Description |
|---|---|---|
| `plan_id` | string | Plan identifier |
| `supplier_id` | string | Supplier identifier |
| `approved_supplier` | boolean | Supplier approval status |
| `lead_time` | number | Quoted lead time |
| `lead_time_realization` | number | Actual lead time |
| `price_history` | JSON list | Yearly unit prices, `[{"year": ..., "unit_price": ...}]` |

**Quality_History**

| Column | Type | Description |
|---|---|---|
| `part_id` | string | Part identifier |
| `period` | string | Month in `YYYY-MM` format |
| `ncr_rate` | number | Non-conformance report rate |
| `ncr_count` | int | Non-conformance report count |
| `scrap_rate` | number | Scrap rate |

`datastore.py` normalizes rate and utilization fields before they reach the rule engine. Any value above 1.0 is divided by 100, so the workbooks may store either fractions or percentages. `required_task_centers` and `price_history` are parsed from JSON, with a delimited-string fallback.

Missing or empty fields are intentional in the `REVIEW` cases and drive the missing-input branches of the decision tree.

### Case sets

`evaluation_datasets/synthetic_dataset49.xlsx` holds the 49-case set used in the decision evaluation, with seven cases per scenario group. `evaluation_datasets/synthetic_dataset7.xlsx` holds the 7-case set used in the explanation evaluation, with one case per group. Each scenario group corresponds to a distinct branch of the decision tree, so every recommendation path is represented. Trigger values were placed above or below the thresholds by a fixed margin to avoid boundary ambiguity.

| Group | Cases (49-set) | Current M/B | Expected label | Description |
|---|---|---|---|---|
| S1 | N001–N007 | MAKE | NO-CHANGE | No MAKE-side trigger satisfied |
| S2 | N008–N014 | BUY | NO-CHANGE | No BUY-side trigger satisfied |
| S3 | N015–N021 | BUY | NO-CHANGE | BUY-side trigger active, in-house feasibility not confirmed |
| S4 | N022–N028 | MAKE | BUY | MAKE-side trigger active, valid outsourcing plan available |
| S5 | N029–N035 | MAKE | BUY | MAKE-side trigger active, outsourcing plan absent, RFQ required |
| S6 | N036–N042 | BUY | MAKE | BUY-side trigger active, in-house feasibility confirmed |
| S7 | N043–N049 | MAKE / BUY | REVIEW | Required input missing or not computable |

The five pilot cases used for language model selection are separate from both evaluation sets.

## Decision logic

### Triggers

The current M/B state selects the evaluation path. Within each path OR logic applies, so one satisfied trigger moves the evaluation forward. Threshold values were derived from aerospace manufacturing reference sources, including capacity utilization series, supplier quality rating bands and procurement price adjustment clauses.

| KPI | Path | Rule ID in `rules.py` | Condition |
|---|---|---|---|
| K1 Task center utilization | MAKE | `MAKE_TRIGGER_UTIL_HIGH` | Maximum utilization across required task centers ≥ 90% |
| K2 Scrap rate | MAKE | `MAKE_TRIGGER_SCRAP_HIGH` | 3-period average ≥ 2% |
| K3 Internal NCR trend | MAKE | `MAKE_TRIGGER_NCR_TREND_UP` | NCR count strictly increasing over 3 periods |
| K4 NCR rate | MAKE | `MAKE_TRIGGER_NCR_HIGH` | 3-period average ≥ 5% |
| K5 Lead time realization | BUY | `BUY_TRIGGER_LEADTIME_OVERRUN` | Realized lead time ≥ 120% of quoted lead time |
| K6 Supplier approval status | BUY | `BUY_TRIGGER_SUPPLIER_UNAPPROVED` | `approved_supplier` is false |
| K7 Year-over-year price increase | BUY | `BUY_TRIGGER_PRICE_INCREASE` | Increase ≥ 10% between the two most recent years |
| K8 Supplier NCR trend | BUY | `BUY_TRIGGER_SUPP_NCR_TREND_UP` | Supplier NCR count strictly increasing over 3 periods |

### Branches and labels

| Path | Branch rule ID | Condition | Label |
|---|---|---|---|
| MAKE | none | No trigger fired | `NO-CHANGE` |
| MAKE | `MAKE_BRANCH_PLAN_EXISTS` | Trigger fired and `plan_id` exists | `BUY` |
| MAKE | `MAKE_BRANCH_PLAN_ABSENT` | Trigger fired and `plan_id` is null | `BUY` |
| BUY | none | No trigger fired and no missing input | `NO-CHANGE` |
| BUY | `BUY_BRANCH_FEASIBLE` | Trigger fired, all required task centers exist and all are below 100% utilization | `MAKE` |
| BUY | `BUY_BRANCH_NOT_FEASIBLE` | Trigger fired and at least one required task center is at or above 100% utilization | `NO-CHANGE` |
| BUY | `BUY_BRANCH_FEASIBILITY_UNKNOWN` | Trigger fired and routing or utilization data is missing | `REVIEW` |
| BUY | `BUY_BRANCH_CAPABILITY_UNKNOWN` | Trigger fired and a required task center has no record | `REVIEW` |

On the MAKE path the plan branch changes the action tags rather than the label. When a plan exists the output reuses the existing sourcing context, otherwise it carries an `RFQ_INIT` action.

Missing evidence returns `REVIEW` rather than a directional decision. The corresponding rule IDs are `MISSING_CURRENT_MAKE_BUY`, `MISSING_REQUIRED_INPUT_MAKE_PATH`, `MISSING_SUBCONTRACT_PLAN` and `MISSING_REQUIRED_INPUT_BUY_TRIGGERS`.

### Rule output package

`evaluate_rules()` returns a fixed structure that is the only input the explanation layer receives.

| Field | Description |
|---|---|
| `part_id` | Evaluated part |
| `decision_label` | `MAKE`, `BUY`, `NO-CHANGE` or `REVIEW` |
| `triggered_rules` | Rule IDs that fired |
| `evidence_cues` | Evidence statements with the observed value and the threshold |
| `action_tags` | Machine-readable next steps, for example `SWITCH_TO_BUY`, `RFQ_INIT`, `MONITOR` |
| `missing_inputs` | Missing fields for `REVIEW` cases, otherwise null |

## Explanation layer

`_build_prompt()` in `llm.py` places the rule output package into a fixed template. The guardrails are carried by that template.

| ID | Guardrail |
|---|---|
| C1 | Evidence-only input. The model works only with the rule output package. |
| C2 | Label immutability. The label is reproduced exactly as assigned. |
| C3 | No unsupported claims. No KPI value, metric or claim outside the rule output. |
| C4 | Fixed output structure. The same template on every run. |
| C5 | REVIEW handling. Missing inputs are listed and a manual check is requested. |

`OllamaHTTPBackend` posts the prompt to `http://localhost:11434/api/generate` with streaming disabled. `format_rule_only()` renders the same package as plain text for the baseline condition.

## Run log

Every run is appended to `logs/mbdss_runs.jsonl` as one JSON object per line, which makes the evaluation replayable.

| Field | Type | Purpose |
|---|---|---|
| `timestamp` | string | UTC run time, added by the logger |
| `part_id` | string | Evaluated part |
| `kpi_package` | object | KPI package passed to the rule engine |
| `rule_output` | object | Full rule output package |
| `llm_model` | string or null | Model used for the explanation, null in rule-only mode |
| `prompt_version` | string | Prompt template version |
| `inference_params` | object or null | Decoding settings |
| `generated_explanation` | string | Final user-facing text |

## Scope and limitations

The prototype is a proof of concept. Live ERP database integration and ERP UI integration are out of scope, and a Streamlit mock plus a synthetic ERP-like dataset stand in for them. The evaluation therefore reflects prototype behaviour under controlled scenario conditions rather than the variability of a production enterprise environment. The thresholds are calibrated for aerospace manufacturing and would need recalibration for other sectors.

## Ethics

The expert evaluation reported in the article involved human participants. Ethical approval was obtained from the Çankaya University Scientific Research and Publication Ethics Board under decision number 2026/13, dated 21.05.2026. Participation was voluntary and expert identities were kept confidential. No participant data is included in this repository.

## License

TBA

## Contact

İhsan Arda Çağlayan, Department of Computer Engineering, Çankaya University, Ankara, Türkiye.
