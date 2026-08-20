import streamlit as st
from pathlib import Path

from datastore import DataStore
from rules import RuleConfig
from llm import OllamaHTTPBackend
from pipeline import run_mb_dss, RunConfig

# --- Paths (resolved relative to this file)
BASE_DIR = Path(__file__).parent
DATASET_PATH = BASE_DIR / "data" / "synthetic_dataset.xlsx"
LOG_PATH = BASE_DIR / "logs" / "mbdss_runs.jsonl"

st.set_page_config(page_title="MB-DSS Prototype", layout="wide")

@st.cache_resource
def load_ds(path: Path) -> DataStore:
    return DataStore.from_excel(path)

# Load dataset
if not DATASET_PATH.exists():
    st.error(f"Dataset not found: {DATASET_PATH}")
    st.stop()

ds = load_ds(DATASET_PATH)

rule_cfg = RuleConfig()
run_cfg = RunConfig(
    prompt_version="v1",
    llm_model_id="gemma3:27b",
)

# LLM backend (Ollama local)
llm = OllamaHTTPBackend(model="gemma3:27b")  # change model tag if needed

st.title("MB-DSS")

# Optional toggle: rule-only vs LLM
mode = st.radio("Output mode", ["llm", "rule_only"], horizontal=True)

part_ids = ds.list_part_ids()
if not part_ids:
    st.error("No part_id found in Part_Master sheet.")
    st.stop()

part_id = st.selectbox("Select a part", part_ids)

col1, col2 = st.columns([1, 2], gap="large")

with col1:
    st.subheader("Part Information")
    st.json(ds.get_part_master(part_id) or {})

with col2:
    st.subheader("Recommendation Output")
    if st.button("AI", type="primary"):
        with st.spinner("Running MB-DSS pipeline..."):
            try:
                result = run_mb_dss(
                    part_id=part_id,
                    datastore=ds,
                    llm=None if mode == "rule_only" else llm,
                    rule_cfg=rule_cfg,
                    run_cfg=run_cfg,
                    log_path=LOG_PATH,
                    mode=mode,
                )
            except Exception as e:
                st.error(f"Pipeline failed: {e}")
                st.stop()

        st.success("Done.")

        # Render final text (template output or rule-only)
        st.markdown(result["explanation_text"])

        # Optional: show debug artifacts
        with st.expander("Show rule output package"):
            st.json(result["rule_output"])