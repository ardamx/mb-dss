# mbdss/rules.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


# =========================
# Configuration (Table 5.4A)
# =========================
@dataclass(frozen=True)
class RuleConfig:
    # MAKE-side triggers
    util_trigger_make: float = 0.90        # >= 90% (high load)
    ncr_rate_avg_3p: float = 0.05          # >= 5% (3-period avg)
    scrap_rate_avg_3p: float = 0.02        # >= 2% (3-period avg)
    trend_window: int = 3                  # "Increasing" over last 3 periods

    # BUY-side triggers
    lead_time_ratio: float = 1.20          # realized / quoted >= 1.20
    price_yoy: float = 0.10                # YoY >= 10%

    # Feasibility
    util_capacity_ok: float = 1.00         # < 100% for all required task centers


# =========================
# Helpers
# =========================
def _last_n(values: List[Optional[float]], n: int) -> Optional[List[float]]:
    """Return last-n values if all present; else None."""
    if len(values) < n:
        return None
    tail = values[-n:]
    if any(v is None for v in tail):
        return None
    return [float(v) for v in tail]  # type: ignore[arg-type]


def _avg_last_n(values: List[Optional[float]], n: int) -> Optional[float]:
    tail = _last_n(values, n)
    if tail is None:
        return None
    return sum(tail) / n


def _is_strictly_increasing(values: List[Optional[float]], n: int) -> Optional[bool]:
    tail = _last_n(values, n)
    if tail is None:
        return None
    return all(tail[i] < tail[i + 1] for i in range(n - 1))


def _compute_yoy(price_history: Optional[List[Dict[str, Any]]]) -> Optional[float]:
    """
    Annual snapshots:
      [{"year": 2025, "unit_price": 100.0}, {"year": 2026, "unit_price": 112.0}]
    YoY = (P_t - P_{t-1}) / P_{t-1}
    """
    if not price_history or len(price_history) < 2:
        return None
    ph = sorted(price_history, key=lambda d: int(d.get("year", 0)))
    prev = ph[-2].get("unit_price")
    curr = ph[-1].get("unit_price")
    if prev is None or curr is None:
        return None
    prev = float(prev)
    curr = float(curr)
    if prev == 0:
        return None
    return (curr - prev) / prev


def _unique_sorted(xs: List[str]) -> List[str]:
    return sorted(list(dict.fromkeys([x for x in xs if x])))


def _out(
    part_id: str,
    decision_label: str,
    triggered_rules: List[str],
    evidence_cues: List[str],
    action_tags: List[str],
    missing_inputs: Optional[List[str]] = None,
) -> Dict[str, Any]:
    return {
        "part_id": part_id,
        "decision_label": decision_label,                # MAKE / BUY / REVIEW / NO-CHANGE
        "triggered_rules": triggered_rules,
        "evidence_cues": evidence_cues,
        "action_tags": action_tags,
        "missing_inputs": None if not missing_inputs else _unique_sorted(missing_inputs),
    }


# =========================
# Main entry
# =========================
def evaluate_rules(kpi_package: Dict[str, Any], cfg: RuleConfig) -> Dict[str, Any]:
    """
    Deterministic decision core (all computations here).

    Input: KPI package (raw inputs only)
      - part_id: str
      - current_make_buy: "MAKE" or "BUY"
      - plan_id: str | None
      - quality_history: list[ {ncr_rate, scrap_rate, ...} ]
      - required_task_centers: list[str] | None
      - task_center_utilization: dict[str, float] | None   # fractions (0..1)
      - subcontract_plan: {approved_supplier, lead_time, lead_time_realization, price_history} | None

    Output: rule output package (LLM input)
      - decision_label: MAKE / BUY / REVIEW / NO-CHANGE
      - triggered_rules, evidence_cues, action_tags, missing_inputs
    """
    part_id = str(kpi_package.get("part_id") or "UNKNOWN")
    current = kpi_package.get("current_make_buy")

    if current not in ("MAKE", "BUY"):
        return _out(
            part_id=part_id,
            decision_label="REVIEW",
            triggered_rules=["MISSING_CURRENT_MAKE_BUY"],
            evidence_cues=["Current make/buy state is missing or invalid."],
            action_tags=["REQUEST_PART_MASTER_FIX"],
            missing_inputs=["current_make_buy"],
        )

    if current == "MAKE":
        return _evaluate_make_path(part_id, kpi_package, cfg)

    # current == "BUY"
    return _evaluate_buy_path(part_id, kpi_package, cfg)


# =========================
# MAKE path: triggers -> BUY recommendation (plan exists vs RFQ)
# =========================
def _evaluate_make_path(part_id: str, kpi: Dict[str, Any], cfg: RuleConfig) -> Dict[str, Any]:
    missing: List[str] = []
    evidence: List[str] = []
    triggered: List[str] = []

    # Required evidence for MAKE-side trigger evaluation
    qh = kpi.get("quality_history")
    req_tcs = kpi.get("required_task_centers")
    tc_util = kpi.get("task_center_utilization")

    if not isinstance(qh, list) or len(qh) == 0:
        missing.append("quality_history")
    if not isinstance(req_tcs, list) or len(req_tcs) == 0:
        missing.append("required_task_centers")
    if not isinstance(tc_util, dict) or len(tc_util) == 0:
        missing.append("task_center_utilization")

    # If routing exists but some task centers missing in utilization map → feasibility evidence incomplete
    if isinstance(req_tcs, list) and isinstance(tc_util, dict) and req_tcs:
        missing_centers = [tc for tc in req_tcs if tc not in tc_util]
        if missing_centers:
            missing.append("task_center_utilization")
            evidence.append(f"Task center utilization is missing for: {', '.join(missing_centers)}")

    # Need at least 3 periods to compute 3P avg and trend
    if isinstance(qh, list) and len(qh) < cfg.trend_window:
        missing.append(f"quality_history (>= {cfg.trend_window} periods)")

    if missing:
        return _out(
            part_id=part_id,
            decision_label="REVIEW",
            triggered_rules=["MISSING_REQUIRED_INPUT_MAKE_PATH"],
            evidence_cues=["Required decision evidence is incomplete for MAKE-side evaluation."] + evidence,
            action_tags=["REQUEST_MISSING_INPUTS", "RE_RUN_RECOMMENDATION"],
            missing_inputs=missing,
        )

    # Extract rates (already normalized as fractions by datastore)
    ncr_rates: List[Optional[float]] = [r.get("ncr_rate") for r in qh]
    ncr_counts: List[Optional[float]] = [r.get("ncr_count") for r in qh]
    scrap_rates: List[Optional[float]] = [r.get("scrap_rate") for r in qh]

    ncr_avg = _avg_last_n(ncr_rates, cfg.trend_window)
    scrap_avg = _avg_last_n(scrap_rates, cfg.trend_window)
    ncr_inc = _is_strictly_increasing(ncr_counts, cfg.trend_window)

    # Utilization (max of required centers)
    util_values = list(tc_util.values())
    util_max = max(util_values) if util_values else None

    # If any computed value is None → treat as missing evidence (Review-only rule)
    if ncr_avg is None:
        missing.append("quality_history.ncr_rate (3P avg)")
    if scrap_avg is None:
        missing.append("quality_history.scrap_rate (3P avg)")
    if ncr_inc is None:
        missing.append("quality_history.ncr_count (trend)")
    if util_max is None:
        missing.append("task_center_utilization (max)")

    if missing:
        return _out(
            part_id=part_id,
            decision_label="REVIEW",
            triggered_rules=["MISSING_REQUIRED_INPUT_MAKE_PATH"],
            evidence_cues=["Required decision evidence is incomplete for MAKE-side evaluation."],
            action_tags=["REQUEST_MISSING_INPUTS", "RE_RUN_RECOMMENDATION"],
            missing_inputs=missing,
        )

    # ---- Triggers (OR)
    if util_max >= cfg.util_trigger_make:
        triggered.append("MAKE_TRIGGER_UTIL_HIGH")
        evidence.append(f"Task center utilization (max): {util_max:.2f} (threshold: ≥ {cfg.util_trigger_make:.2f})")

    if scrap_avg >= cfg.scrap_rate_avg_3p:
        triggered.append("MAKE_TRIGGER_SCRAP_HIGH")
        evidence.append(f"Scrap rate (3P avg): {scrap_avg:.0%} (threshold: ≥ {cfg.scrap_rate_avg_3p:.0%})")

    if ncr_avg >= cfg.ncr_rate_avg_3p:
        triggered.append("MAKE_TRIGGER_NCR_HIGH")
        evidence.append(f"NCR rate (3P avg): {ncr_avg:.0%} (threshold: ≥ {cfg.ncr_rate_avg_3p:.0%})")

    if ncr_inc is True:
        triggered.append("MAKE_TRIGGER_NCR_TREND_UP")
        evidence.append(f"NCR count trend: increasing over last {cfg.trend_window} periods")

    if not triggered:
        return _out(
            part_id=part_id,
            decision_label="NO-CHANGE",
            triggered_rules=[],
            evidence_cues=["No reassessment trigger was detected for the current MAKE setup."],
            action_tags=["MONITOR"],
            missing_inputs=None,
        )

    # Branch: plan exists vs not (plan_id affects the “next step”, not the label)
    plan_id = kpi.get("plan_id")
    action_tags = ["SWITCH_TO_BUY", "UPDATE_MBCODE_AND_PLANS"]

    if plan_id:
        triggered.append("MAKE_BRANCH_PLAN_EXISTS")
        evidence.append("Subcontract plan context: plan_id exists (reuse existing plan).")
        action_tags.append("REUSE_EXISTING_PLAN")
    else:
        triggered.append("MAKE_BRANCH_PLAN_ABSENT")
        evidence.append("Subcontract plan context: plan_id is null (RFQ required).")
        action_tags.append("RFQ_INIT")

    return _out(
        part_id=part_id,
        decision_label="BUY",
        triggered_rules=triggered,
        evidence_cues=evidence,
        action_tags=action_tags,
        missing_inputs=None,
    )


# =========================
# BUY path: triggers -> feasibility -> MAKE / NO-CHANGE / REVIEW
# =========================
def _evaluate_buy_path(part_id: str, kpi: Dict[str, Any], cfg: RuleConfig) -> Dict[str, Any]:
    missing: List[str] = []
    evidence: List[str] = []
    triggered: List[str] = []

    subcontract = kpi.get("subcontract_plan")
    if not isinstance(subcontract, dict):
        return _out(
            part_id=part_id,
            decision_label="REVIEW",
            triggered_rules=["MISSING_SUBCONTRACT_PLAN"],
            evidence_cues=["Subcontract plan evidence is missing for BUY-side evaluation."],
            action_tags=["REQUEST_SUBCONTRACT_DATA", "RE_RUN_RECOMMENDATION"],
            missing_inputs=["subcontract_plan"],
        )

    approved = subcontract.get("approved_supplier")
    lt = subcontract.get("lead_time")
    lt_real = subcontract.get("lead_time_realization")
    ph = subcontract.get("price_history")
    qh = kpi.get("quality_history")

    # Evaluate triggers when computable; track "unknowns"
    # Approved supplier trigger
    if approved is None:
        missing.append("subcontract_plan.approved_supplier")
    elif approved is False:
        triggered.append("BUY_TRIGGER_SUPPLIER_UNAPPROVED")
        evidence.append("Supplier approval: unapproved (approved_supplier = false).")

    # Lead time ratio trigger
    ratio: Optional[float] = None
    if lt is None or lt_real is None or float(lt) == 0:
        missing.append("subcontract_plan.lead_time / lead_time_realization")
    else:
        ratio = float(lt_real) / float(lt)
        if ratio >= cfg.lead_time_ratio:
            triggered.append("BUY_TRIGGER_LEADTIME_OVERRUN")
            evidence.append(f"Supplier lead time realization ratio: {ratio:.2f} (threshold: ≥ {cfg.lead_time_ratio:.2f})")

    # Price YoY trigger
    yoy = _compute_yoy(ph)
    if yoy is None:
        missing.append("subcontract_plan.price_history")
    else:
        if yoy >= cfg.price_yoy:
            triggered.append("BUY_TRIGGER_PRICE_INCREASE")
            evidence.append(f"Supplier price change (YoY): {yoy:.0%} (threshold: ≥ {cfg.price_yoy:.0%})")
    
    # Supplier NCR trend trigger
    if not isinstance(qh, list) or len(qh) < cfg.trend_window:
        missing.append(f"quality_history.ncr_count (>= {cfg.trend_window} periods)")
    else:
        supplier_ncr_counts: List[Optional[float]] = [r.get("ncr_count") for r in qh]
        supplier_ncr_inc = _is_strictly_increasing(supplier_ncr_counts, cfg.trend_window)

        if supplier_ncr_inc is None:
            missing.append("quality_history.ncr_count (supplier trend)")
        elif supplier_ncr_inc is True:
            triggered.append("BUY_TRIGGER_SUPP_NCR_TREND_UP")
            evidence.append(f"Supplier NCR count trend: increasing over last {cfg.trend_window} periods")

    # If no triggers fired:
    # - If there are unknowns, we cannot confidently conclude NO-CHANGE → REVIEW
    # - Else → NO-CHANGE
    if not triggered:
        if missing:
            return _out(
                part_id=part_id,
                decision_label="REVIEW",
                triggered_rules=["MISSING_REQUIRED_INPUT_BUY_TRIGGERS"],
                evidence_cues=[
                    "Required decision evidence is incomplete; BUY-side triggers cannot be fully evaluated."
                ],
                action_tags=["REQUEST_MISSING_INPUTS", "RE_RUN_RECOMMENDATION"],
                missing_inputs=missing,
            )
        return _out(
            part_id=part_id,
            decision_label="NO-CHANGE",
            triggered_rules=[],
            evidence_cues=["No reassessment trigger was detected for the current BUY setup."],
            action_tags=["MONITOR"],
            missing_inputs=None,
        )

    # Triggers exist → must evaluate feasibility (BUY → MAKE)
    req_tcs = kpi.get("required_task_centers")
    tc_util = kpi.get("task_center_utilization")

    if not isinstance(req_tcs, list) or len(req_tcs) == 0:
        missing.append("required_task_centers")
    if not isinstance(tc_util, dict) or len(tc_util) == 0:
        missing.append("task_center_utilization")

    if missing:
        # REVIEW only for missing evidence (your rule)
        triggered.append("BUY_BRANCH_FEASIBILITY_UNKNOWN")
        evidence.append("Feasibility summary: UNKNOWN (routing/task center mapping or utilization data missing).")
        return _out(
            part_id=part_id,
            decision_label="REVIEW",
            triggered_rules=triggered,
            evidence_cues=evidence,
            action_tags=["REQUEST_FEASIBILITY_INPUTS", "RE_RUN_RECOMMENDATION"],
            missing_inputs=missing,
        )

    # Capability: all required task centers must exist in utilization map
    missing_centers = [tc for tc in req_tcs if tc not in tc_util]
    if missing_centers:
        triggered.append("BUY_BRANCH_CAPABILITY_UNKNOWN")
        evidence.append(f"Routing-to-task-center matching: UNKNOWN (missing task center records: {', '.join(missing_centers)}).")
        return _out(
            part_id=part_id,
            decision_label="REVIEW",
            triggered_rules=triggered,
            evidence_cues=evidence,
            action_tags=["REQUEST_TASK_CENTER_DATA", "RE_RUN_RECOMMENDATION"],
            missing_inputs=["task_center_utilization"],
        )

    # Capacity: all utilizations must be < 100%
    overloaded = [tc for tc in req_tcs if float(tc_util.get(tc, 1.0)) >= cfg.util_capacity_ok]
    if not overloaded:
        triggered.append("BUY_BRANCH_FEASIBLE")
        evidence.append("Routing-to-task-center matching: OK.")
        evidence.append("Task center utilization suitability: OK (all required centers < 100%).")
        return _out(
            part_id=part_id,
            decision_label="MAKE",
            triggered_rules=triggered,
            evidence_cues=evidence,
            action_tags=["SWITCH_TO_MAKE", "UPDATE_MBCODE_AND_PLANS"],
            missing_inputs=None,
        )

    # Not feasible → retain BUY, but suggest mitigation actions
    triggered.append("BUY_BRANCH_NOT_FEASIBLE")
    evidence.append(f"Task center utilization suitability: NOT OK (utilization ≥ 100% for: {', '.join(overloaded)}).")
    return _out(
        part_id=part_id,
        decision_label="NO-CHANGE",
        triggered_rules=triggered,
        evidence_cues=evidence,
        action_tags=["RETAIN_BUY", "SUPPLIER_MITIGATION", "MONITOR"],
        missing_inputs=None,
    )