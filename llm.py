from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
import json
import requests


class LLMBackend(ABC):
    @abstractmethod
    def generate(self, prompt: str, **kwargs) -> str:
        ...

GLOSSARY = """
Glossary (use these expansions when terms appear):
- NCR: Non-Conformance Report (quality nonconformance report)
- OTD: On-Time Delivery
- YoY: Year-over-Year
- T/C: Task Center
- M/B: Make-or-Buy
- RFQ: Request for Quotation
""".strip()


def _build_prompt(rule_output: Dict[str, Any], prompt_version: str) -> str:
    decision_label = str(rule_output.get("decision_label") or "").strip().upper()

    return f"""
{GLOSSARY}

You are an ERP decision support explainer.

OUTPUT TEMPLATE (follow exactly; no extra text, no preamble):
Recommended M/B Code: {decision_label}

Summary:
(1–2 short sentences about the recommendation outcome ONLY)

Key Drivers:
• (1–3 bullets; MUST be supported by Triggered Rules OR Evidence Cues)

Evidence Cues:
• (copy each evidence cue EXACTLY as provided)

Interpretation:
(2–4 short sentences; must be consistent with decision_label and the Evidence Cues)

Feasibility Summary:
(ONE line only: OK / NOT OK / UNKNOWN + short reason; ONLY use feasibility-related cues; ONLY show when decision_label is MAKE)

Suggested Next Steps:
• (1–3 bullets derived from Action Tags; rewrite tags into human steps)

Caveats:
(If decision_label is REVIEW, include: "Missing inputs: a / b / c"; else write "None.")

INPUT (rule output package as JSON):
{json.dumps(rule_output, ensure_ascii=False, indent=2)}
""".strip()


def generate_explanation(
    rule_output: Dict[str, Any],
    llm: LLMBackend,
    prompt_version: str,
    inference_params: Dict[str, Any]
) -> str:
    prompt = _build_prompt(rule_output, prompt_version)
    return llm.generate(prompt, **inference_params)


def format_rule_only(rule_output: Dict[str, Any]) -> str:
    lines = [
        f"Recommended M/B Code: {rule_output.get('decision_label')}",
        "",
        "Evidence Cues:",
        *[f"• {x}" for x in (rule_output.get("evidence_cues") or [])],
        "",
        "Suggested Next Steps:",
        *[f"• {x}" for x in (rule_output.get("action_tags") or [])],
    ]
    mi = rule_output.get("missing_inputs")
    if mi:
        lines += ["", "Caveats:", f"Missing inputs: {' / '.join(mi)}"]
    return "\n".join(lines)


class OllamaHTTPBackend(LLMBackend):
    """
    Calls local Ollama server (default: http://localhost:11434).
    """
    def __init__(self, model: str, base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url.rstrip("/")

    def generate(
        self,
        prompt: str,
        temperature: float = 0.1,
        top_p: float = 1.0,
        max_tokens: int = 800,
        seed: int = 42,
        **_
    ) -> str:
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                "top_p": top_p,
                "num_predict": max_tokens,
                # seed: Ollama supports seed for some backends; harmless if ignored
                "seed": seed,
            }
        }
        r = requests.post(url, json=payload, timeout=180)
        r.raise_for_status()
        data = r.json()
        return (data.get("response") or "").strip()