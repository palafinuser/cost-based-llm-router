import os

import streamlit as st
from api_client import RouterAPIClient, RouterAPIError

st.set_page_config(page_title="Playground - LLM Router", layout="wide")


def get_client() -> RouterAPIClient:
    default_url = os.getenv("ROUTER_API_URL", "http://localhost:8000")
    api_url = st.sidebar.text_input(
        "Backend URL", value=st.session_state.get("api_url", default_url)
    )
    st.session_state["api_url"] = api_url
    return RouterAPIClient(base_url=api_url)


st.title("Playground")
client = get_client()

model_options = ["auto"]
try:
    models = client.list_models()
    model_options.extend([m["model_identifier"] for m in models if m.get("enabled", True)])
except RouterAPIError as exc:
    st.warning(f"Could not load models: {exc}")

if "playground_prompt" not in st.session_state:
    st.session_state["playground_prompt"] = ""

prompt = st.text_area(
    "Prompt", key="playground_prompt", height=140, placeholder="Enter your prompt..."
)

col1, col2, col3 = st.columns(3)
with col1:
    selected_model = st.selectbox("Model", options=model_options, index=0)
    policy = st.selectbox(
        "Routing Policy", options=["balanced", "cost_first", "quality_first", "adaptive"], index=0
    )
with col2:
    quality_requirement = st.selectbox(
        "Quality Requirement", options=["basic", "standard", "high"], index=1
    )
    max_cost = st.number_input(
        "Max Cost (0 = no limit)", min_value=0.0, value=0.0, step=0.001, format="%.6f"
    )
with col3:
    max_latency_ms = st.number_input(
        "Max Latency ms (0 = no limit)", min_value=0, value=0, step=100
    )
    temperature = st.slider("Temperature", min_value=0.0, max_value=2.0, value=0.2, step=0.1)
    max_tokens = st.number_input("Max Tokens (0 = default)", min_value=0, value=256, step=32)


def _clear_playground() -> None:
    st.session_state["playground_prompt"] = ""
    st.session_state.pop("last_chat_result", None)


btn_col1, btn_col2 = st.columns([1, 5])
submit = btn_col1.button("Submit", type="primary")
btn_col2.button("Clear", on_click=_clear_playground)

if submit:
    if not prompt.strip():
        st.error("Prompt must not be blank.")
    else:
        payload: dict = {
            "prompt": prompt,
            "model": selected_model,
            "policy": policy,
            "quality_requirement": quality_requirement,
            "temperature": temperature,
        }
        if max_cost > 0:
            payload["max_cost"] = max_cost
        if max_latency_ms > 0:
            payload["max_latency_ms"] = int(max_latency_ms)
        if max_tokens > 0:
            payload["max_tokens"] = int(max_tokens)

        with st.spinner("Sending request to router..."):
            try:
                st.session_state["last_chat_result"] = client.chat(payload)
            except RouterAPIError as exc:
                st.error(f"Request failed ({exc.code or exc.status_code}): {exc}")

result = st.session_state.get("last_chat_result")
if result:
    st.subheader("Response")
    st.write(result["response"])

    routing = result["routing"]
    usage = result["usage"]

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Selected Model", routing["selected_model"])
    m2.metric("Provider", routing["provider"])
    m3.metric("Latency (ms)", result["latency_ms"])
    m4.metric("Cache Hit", "Yes" if result["cache_hit"] else "No")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Estimated Cost", str(result["estimated_cost"]))
    c2.metric("Recorded Cost", str(result["recorded_cost"]))
    c3.metric("Usage Source", result["usage_source"])
    c4.metric(
        "Tokens (In / Out / Total)",
        f"{usage['input_tokens']} / {usage['output_tokens']} / {usage['total_tokens']}",
    )

    with st.expander("Routing Decision Details", expanded=True):
        task_cls = routing.get("task_classification")
        if task_cls:
            st.write(
                f"**Detected Task:** `{task_cls['task']}` | "
                f"**Complexity:** `{task_cls['complexity']}` | "
                f"**Reasoning Required:** `{task_cls['reasoning_required']}`"
            )
        st.write(f"**Policy:** `{routing['policy']}`")
        st.write(f"**Reason:** {routing['reason']}")
        st.write(
            f"**Fallback Used:** `{routing['fallback_used']}` | "
            f"**Exploration Used:** `{routing.get('exploration_used', False)}`"
        )
        st.write(f"**Candidates:** `{routing.get('candidates', [])}`")
        st.write("**Excluded:**", routing.get("excluded", {}))
        if routing.get("adaptive_scores"):
            st.write("**Adaptive UCB Candidate Scores:**")
            st.dataframe(routing["adaptive_scores"], use_container_width=True)

    with st.expander("Rate This Response (Optional Feedback)"):
        fb_rating = st.slider("Rating (1-5)", min_value=1, max_value=5, value=4)
        fb_thumbs = st.radio("Helpful?", options=["Thumbs Up", "Thumbs Down"], horizontal=True)
        if st.button("Submit Feedback"):
            try:
                client.submit_feedback(
                    {
                        "request_id": result["request_id"],
                        "rating": fb_rating,
                        "thumbs_up": fb_thumbs == "Thumbs Up",
                    }
                )
                st.success("Feedback recorded.")
            except RouterAPIError as exc:
                st.error(f"Could not submit feedback: {exc}")
