from typing import Dict, Any

def build_kpi_package(part_id: str, ds: "DataStore") -> Dict[str, Any]:
    part = ds.get_part_master(part_id)
    if part is None:
        return {"part_id": part_id, "current_make_buy": None, "plan_id": None}

    quality_hist = ds.get_quality_history(part_id)
    plan = ds.get_production_plan(part_id)

    tc_map_all = ds.get_task_center_utilization_map()
    required_tcs = plan.get("required_task_centers") if plan else None

    if required_tcs:
        tc_util = {tc: tc_map_all.get(tc) for tc in required_tcs if tc in tc_map_all}
    else:
        tc_util = None

    subcontract = ds.get_subcontract_plan(part.get("plan_id"))

    return {
        "part_id": part_id,
        "current_make_buy": part.get("current_make_buy"),
        "plan_id": part.get("plan_id"),
        "quality_history": quality_hist,
        "required_task_centers": required_tcs,
        "task_center_utilization": tc_util,
        "subcontract_plan": subcontract,
    }