from __future__ import annotations
from dataclasses import dataclass
from typing import Optional, Dict, Any, Union
from pathlib import Path

from aggregation import build_kpi_package
from rules import evaluate_rules, RuleConfig
from llm import generate_explanation, format_rule_only, LLMBackend
from logging_store import append_jsonl


@dataclass
class RunConfig:
    prompt_version: str = "v1"
    llm_model_id: str = "gemma3:27b"
    inference_params: Dict[str, Any] = None

    def __post_init__(self):
        if self.inference_params is None:
            self.inference_params = {
                "temperature": 0.1,
                "top_p": 1.0,
                "max_tokens": 800,
                "seed": 42,
            }


def run_mb_dss(
    part_id: str,
    datastore: "DataStore",
    llm: Optional[LLMBackend],
    rule_cfg: RuleConfig,
    run_cfg: RunConfig,
    log_path: Union[str, Path],
    mode: str = "llm",  # "llm" or "rule_only"
) -> Dict[str, Any]:

    kpi_package = build_kpi_package(part_id=part_id, ds=datastore)
    rule_output = evaluate_rules(kpi_package=kpi_package, cfg=rule_cfg)

    if mode == "rule_only" or llm is None:
        explanation_text = format_rule_only(rule_output)
        llm_model_id = None
        inference_params = None
    else:
        explanation_text = generate_explanation(
            rule_output=rule_output,
            llm=llm,
            prompt_version=run_cfg.prompt_version,
            inference_params=run_cfg.inference_params,
        )
        llm_model_id = run_cfg.llm_model_id
        inference_params = run_cfg.inference_params

    log_entry = {
        "part_id": part_id,
        "kpi_package": kpi_package,
        "rule_output": rule_output,
        "llm_model": llm_model_id,
        "prompt_version": run_cfg.prompt_version,
        "inference_params": inference_params,
        "generated_explanation": explanation_text,
    }
    append_jsonl(log_path, log_entry)

    return {
        "part_id": part_id,
        "kpi_package": kpi_package,
        "rule_output": rule_output,
        "explanation_text": explanation_text,
    }