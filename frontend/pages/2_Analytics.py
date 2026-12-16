import os

import pandas as pd
import streamlit as st
from api_client import RouterAPIClient, RouterAPIError

st.set_page_config(page_title="Analytics - LLM Router", layout="wide")


def get_client() -> RouterAPIClient:
    default_url = os.getenv("ROUTER_API_URL", "http://localhost:8000")
    api_url = st.sidebar.text_input(
        "Backend URL", value=st.session_state.get("api_url", default_url)
    )
    st.session_state["api_url"] = api_url
    return RouterAPIClient(base_url=api_url)


st.title("Analytics")
st.info(
    "Note: Mock models report simulated costs (`usage_source='simulated'`), "
    "Ollama reports local inference tokens with $0 API spend (`usage_source='local'`), "
    "and cache hits report `recorded_cost=0` with savings in `estimated_cache_savings`."
)

client = get_client()

try:
    with st.spinner("Loading analytics..."):
        overview = client.analytics_overview()
        models_data = client.analytics_models()
        usage_data = client.analytics_usage()
        perf_data = client.analytics_performance()
except RouterAPIError as exc:
    st.error(f"Failed to load analytics: {exc}")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Requests", overview["total_requests"])
c2.metric("Successful", overview["successful_requests"])
c3.metric("Failed", overview["failed_requests"])
c4.metric("Rejected (Budget)", overview["rejected_requests"])

c5, c6, c7, c8 = st.columns(4)
c5.metric("Cache Hit Rate", f"{overview['cache_hit_rate']}%")
c6.metric("Recorded Cost", str(overview["total_recorded_cost"]))
c7.metric("Est. Cache Savings", str(overview["estimated_cache_savings"]))
c8.metric("Avg Latency (ms)", overview["average_latency_ms"])

f1, f2 = st.columns(2)
f1.metric("Fallback Count", overview["fallback_count"])
f2.metric("Adaptive Explorations", overview.get("exploration_count", 0))

st.subheader("Adaptive Performance by Model & Task")
if not perf_data:
    st.write("No adaptive performance statistics recorded yet.")
else:
    st.dataframe(pd.DataFrame(perf_data), use_container_width=True)

st.subheader("Per-Model Distribution")
if not models_data:
    st.write("No model request data yet.")
else:
    df_models = pd.DataFrame(models_data)
    st.dataframe(df_models, use_container_width=True)
    st.bar_chart(df_models.set_index("model_name")["request_count"])

st.subheader("Daily Usage")
if not usage_data:
    st.write("No daily usage data yet.")
else:
    df_daily = pd.DataFrame(usage_data)
    st.dataframe(df_daily, use_container_width=True)
    st.line_chart(df_daily.set_index("date")["request_count"])
