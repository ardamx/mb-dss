from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from pathlib import Path
import json
import pandas as pd
import re


def _to_float(x: Any) -> Optional[float]:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    try:
        return float(x)
    except Exception:
        return None


def _normalize_rate(x: Any) -> Optional[float]:
    """
    Accepts either fraction (0.05) or percent (5 or '5%').
    Returns fraction in [0, 1+].
    """
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    if isinstance(x, str):
        s = x.strip().replace("%", "")
        v = _to_float(s)
    else:
        v = _to_float(x)
    if v is None:
        return None
    if v > 1.0:
        return v / 100.0
    return v


def _parse_list_field(x: Any) -> Optional[List[str]]:
    """
    Parses required_task_centers from JSON list or delimited string.
    """
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    if isinstance(x, list):
        return [str(i).strip() for i in x if str(i).strip()]
    s = str(x).strip()
    if not s:
        return None
    if s.startswith("[") and s.endswith("]"):
        try:
            arr = json.loads(s)
            if isinstance(arr, list):
                return [str(i).strip() for i in arr if str(i).strip()]
        except Exception:
            pass
    parts = re.split(r"[,/;|\s]+", s)
    parts = [p.strip() for p in parts if p.strip()]
    return parts or None


def _parse_price_history(x: Any) -> Optional[List[Dict[str, Any]]]:
    """
    Parses price_history from JSON list or delimited pairs.
    """
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None

    if isinstance(x, list):
        out = []
        for it in x:
            if isinstance(it, dict) and "year" in it and "unit_price" in it:
                out.append({"year": int(it["year"]), "unit_price": float(it["unit_price"])})
        return sorted(out, key=lambda d: d["year"]) or None

    s = str(x).strip()
    if not s:
        return None

    if s.startswith("[") and s.endswith("]"):
        try:
            arr = json.loads(s)
            if isinstance(arr, list):
                out = []
                for it in arr:
                    if isinstance(it, dict) and "year" in it and "unit_price" in it:
                        out.append({"year": int(it["year"]), "unit_price": float(it["unit_price"])})
                return sorted(out, key=lambda d: d["year"]) or None
        except Exception:
            pass

    pairs = re.split(r"[;,|]+", s)
    out = []
    for p in pairs:
        p = p.strip()
        if not p:
            continue
        if ":" in p:
            y, v = p.split(":", 1)
        elif "=" in p:
            y, v = p.split("=", 1)
        else:
            continue
        yv = _to_float(y.strip())
        vv = _to_float(v.strip())
        if yv is None or vv is None:
            continue
        out.append({"year": int(yv), "unit_price": float(vv)})
    return sorted(out, key=lambda d: d["year"]) or None


@dataclass
class DataStore:
    part_master: pd.DataFrame
    task_center: pd.DataFrame
    production_plan: pd.DataFrame
    subcontract_plan: pd.DataFrame
    quality_history: pd.DataFrame

    @classmethod
    def from_excel(cls, path: Path | str) -> "DataStore":
        path = Path(path)
        pm = pd.read_excel(path, sheet_name="Part_Master")
        tc = pd.read_excel(path, sheet_name="Task_Center")
        pp = pd.read_excel(path, sheet_name="Part_Production_Plan")
        sp = pd.read_excel(path, sheet_name="Subcontract_Plan")
        qh = pd.read_excel(path, sheet_name="Quality_History")

        for df in (pm, tc, pp, sp, qh):
            df.columns = [c.strip() for c in df.columns]

        return cls(pm, tc, pp, sp, qh)

    def list_part_ids(self) -> List[str]:
        return sorted(self.part_master["part_id"].astype(str).unique().tolist())

    def get_part_master(self, part_id: str) -> Optional[Dict[str, Any]]:
        df = self.part_master[self.part_master["part_id"].astype(str) == str(part_id)]
        if df.empty:
            return None
        row = df.iloc[0].to_dict()
        return {
            "part_id": str(row.get("part_id")),
            "current_make_buy": str(row.get("current_make_buy")).strip().upper() if row.get("current_make_buy") is not None else None,
            "plan_id": None if pd.isna(row.get("plan_id")) else str(row.get("plan_id")),
        }

    def get_quality_history(self, part_id: str) -> List[Dict[str, Any]]:
        df = self.quality_history[self.quality_history["part_id"].astype(str) == str(part_id)].copy()
        if df.empty:
            return []
        if "period" in df.columns:
            df = df.sort_values("period")

        out: List[Dict[str, Any]] = []
        for _, r in df.iterrows():
            out.append({
                "period": r.get("period"),
                "ncr_rate": _normalize_rate(r.get("ncr_rate")),
                "ncr_count": None if pd.isna(r.get("ncr_count")) else int(r.get("ncr_count")),
                "scrap_rate": _normalize_rate(r.get("scrap_rate")),
            })
        return out

    def get_production_plan(self, part_id: str) -> Optional[Dict[str, Any]]:
        df = self.production_plan[self.production_plan["part_id"].astype(str) == str(part_id)]
        if df.empty:
            return None
        row = df.iloc[0].to_dict()
        return {
            "part_id": str(row.get("part_id")),
            "required_task_centers": _parse_list_field(row.get("required_task_centers")),
        }

    def get_task_center_utilization_map(self) -> Dict[str, float]:
        """
        Returns utilization by task_center_no as a fraction (0..1).
        Accepts values stored as 0..1 or 0..100.
        """
        m: Dict[str, float] = {}
        for _, r in self.task_center.iterrows():
            tc_no = str(r.get("task_center_no")).strip()
            u = _to_float(r.get("utilization_pct"))
            if tc_no and u is not None:
                if u > 1.0:
                    u = u / 100.0
                m[tc_no] = float(u)
        return m

    def get_subcontract_plan(self, plan_id: Optional[str]) -> Optional[Dict[str, Any]]:
        if not plan_id:
            return None
        df = self.subcontract_plan[self.subcontract_plan["plan_id"].astype(str) == str(plan_id)]
        if df.empty:
            return None
        row = df.iloc[0].to_dict()
        return {
            "plan_id": str(row.get("plan_id")),
            "supplier_id": None if pd.isna(row.get("supplier_id")) else str(row.get("supplier_id")),
            "approved_supplier": None if pd.isna(row.get("approved_supplier")) else bool(row.get("approved_supplier")),
            "lead_time": _to_float(row.get("lead_time")),
            "lead_time_realization": _to_float(row.get("lead_time_realization")),
            "price_history": _parse_price_history(row.get("price_history")),
        }