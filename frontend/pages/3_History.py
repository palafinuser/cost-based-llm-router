import os

import pandas as pd
import streamlit as st
from api_client import RouterAPIClient, RouterAPIError

st.set_page_config(page_title="Request History - LLM Router", layout="wide")


def get_client() -> RouterAPIClient:
    default_url = os.getenv("ROUTER_API_URL", "http://localhost:8000")
    api_url = st.sidebar.text_input(
        "Backend URL", value=st.session_state.get("api_url", default_url)
    )
    st.session_state["api_url"] = api_url
    return RouterAPIClient(base_url=api_url)


st.title("Request History")
client = get_client()

col1, col2 = st.columns(2)
limit = col1.selectbox("Page size", options=[10, 20, 50, 100], index=1)
offset = col2.number_input("Offset", min_value=0, value=0, step=int(limit))

try:
    with st.spinner("Loading request history..."):
        data = client.analytics_recent_requests(limit=int(limit), offset=int(offset))
except RouterAPIError as exc:
    st.error(f"Failed to load history: {exc}")
    st.stop()

items = data.get("items", [])
total = data.get("total", 0)
st.caption(f"Showing {len(items)} of {total} requests (prompts and secrets are excluded).")

if not items:
    st.info("No requests recorded yet.")
else:
    columns = [
        "request_id",
        "model",
        "provider",
        "routing_policy",
        "status",
        "estimated_cost",
        "recorded_cost",
        "usage_source",
        "latency_ms",
        "cache_hit",
        "fallback_used",
        "created_at",
    ]
    df = pd.DataFrame(items)
    available_cols = [c for c in columns if c in df.columns]
    st.dataframe(df[available_cols], use_container_width=True)
