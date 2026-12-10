import os

import streamlit as st
from api_client import RouterAPIClient, RouterAPIError

st.set_page_config(page_title="Cost-Aware Model Router", layout="wide")


def get_client() -> RouterAPIClient:
    default_url = os.getenv("ROUTER_API_URL", "http://localhost:8000")
    if "api_url" not in st.session_state:
        st.session_state["api_url"] = default_url
    api_url = st.sidebar.text_input("Backend URL", key="api_url")
    return RouterAPIClient(base_url=api_url)


st.title("Cost-Aware Model Router")
st.caption(
    "Testing interface for routing, exact caching, local Ollama inference, budgets, and analytics."
)

client = get_client()

st.subheader("System Status")
col1, col2 = st.columns(2)
with col1:
    try:
        health = client.health()
        st.success(f"Gateway healthy (`{health.get('status', 'ok')}`)")
    except RouterAPIError as exc:
        st.error(f"Gateway unreachable: {exc}")

with col2:
    try:
        providers = client.providers().get("providers", [])
        for p in providers:
            name = p["name"]
            if p["available"]:
                extra = (
                    f" ({p['models_available']} models)"
                    if p.get("models_available") is not None
                    else ""
                )
                st.info(f"Provider `{name}`: available{extra}")
            else:
                st.warning(f"Provider `{name}`: unavailable")
    except RouterAPIError as exc:
        st.warning(f"Could not fetch provider status: {exc}")

st.markdown(
    "Use the pages in the sidebar to test **Playground**, **Analytics**, **History**, **Budget and Cache**, and **Models**."
)
