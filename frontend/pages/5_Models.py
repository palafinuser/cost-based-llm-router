import os

import pandas as pd
import streamlit as st
from api_client import RouterAPIClient, RouterAPIError

st.set_page_config(page_title="Models - LLM Router", layout="wide")


def get_client() -> RouterAPIClient:
    default_url = os.getenv("ROUTER_API_URL", "http://localhost:8000")
    api_url = st.sidebar.text_input(
        "Backend URL", value=st.session_state.get("api_url", default_url)
    )
    st.session_state["api_url"] = api_url
    return RouterAPIClient(base_url=api_url)


st.title("Models")
client = get_client()

st.subheader("Registered Models")
models: list[dict] = []
try:
    models = client.list_models()
    if not models:
        st.info("No models registered.")
    else:
        st.dataframe(pd.DataFrame(models), use_container_width=True)
except RouterAPIError as exc:
    st.error(f"Failed to fetch models: {exc}")

if models:
    st.subheader("Enable / Disable Registered Model")
    model_ids = [m["model_identifier"] for m in models]
    status_by_id = {m["model_identifier"]: bool(m["enabled"]) for m in models}
    col_sel, col_btn = st.columns([3, 1])
    target_id = col_sel.selectbox("Select Model", options=model_ids, key="toggle_model_select")
    currently_enabled = status_by_id[target_id]
    action_label = "Disable Model" if currently_enabled else "Enable Model"
    if col_btn.button(action_label):
        try:
            updated = client.set_model_enabled(target_id, not currently_enabled)
            state_text = "enabled" if updated["enabled"] else "disabled"
            st.success(f"Model `{target_id}` is now {state_text}.")
            st.rerun()
        except RouterAPIError as exc:
            st.error(f"Failed to update model status: {exc}")

    st.subheader("Run Benchmark Evaluation")
    b_col1, b_col2 = st.columns([3, 1])
    bench_target = b_col1.selectbox(
        "Model to Benchmark", options=model_ids, key="bench_model_select"
    )
    update_tier = b_col1.checkbox("Update quality tier from benchmark scores", value=False)
    if b_col2.button("Run Benchmark"):
        try:
            res = client.benchmark_model(bench_target, update_quality_tier=update_tier)
            st.success(f"Benchmarked `{bench_target}` (tier: {res['quality_tier']}).")
            st.json(res["task_scores"])
        except RouterAPIError as exc:
            st.error(f"Benchmark failed: {exc}")

st.subheader("Ollama Local Discovery")
discovered_names: list[str] = []
try:
    discovery = client.discover_ollama_models()
    if not discovery.get("available"):
        st.warning("Ollama server is currently unavailable.")
    elif not discovery.get("models"):
        st.info("Ollama is available, but no local models are installed yet.")
    else:
        discovered_names = [m["model_name"] for m in discovery["models"]]
        st.dataframe(pd.DataFrame(discovery["models"]), use_container_width=True)
except RouterAPIError as exc:
    st.warning(f"Could not discover Ollama models: {exc}")

st.subheader("Register Local Ollama Model")
with st.form("register_model_form"):
    default_name = discovered_names[0] if discovered_names else "llama3.2:1b"
    model_name = st.text_input("Ollama Model Name (from `ollama list`)", value=default_name)
    model_identifier = st.text_input(
        "Router Model Identifier", value=f"ollama-{default_name.replace(':', '-')}"
    )
    quality_tier = st.selectbox("Quality Tier", options=["low", "medium", "high"], index=1)
    expected_latency_ms = st.number_input("Expected Latency (ms)", min_value=0, value=800, step=100)
    max_context_tokens = st.number_input("Max Context Tokens", min_value=1, value=8192, step=1024)
    capabilities_raw = st.text_input("Capabilities (comma-separated)", value="chat")
    enabled = st.checkbox("Enabled for routing", value=True)
    register_btn = st.form_submit_button("Register Model")

if register_btn:
    capabilities = [c.strip() for c in capabilities_raw.split(",") if c.strip()]
    try:
        saved = client.register_model(
            {
                "model_identifier": model_identifier,
                "provider_name": "ollama",
                "model_name": model_name,
                "quality_tier": quality_tier,
                "input_price_per_million": 0,
                "output_price_per_million": 0,
                "expected_latency_ms": int(expected_latency_ms),
                "max_context_tokens": int(max_context_tokens),
                "capabilities": capabilities,
                "enabled": enabled,
            }
        )
        st.success(f"Registered `{saved['model_identifier']}` ({saved['model_name']}).")
        st.rerun()
    except RouterAPIError as exc:
        st.error(f"Registration failed: {exc}")
