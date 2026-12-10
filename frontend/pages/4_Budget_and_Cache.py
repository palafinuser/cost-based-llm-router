import os

import streamlit as st
from api_client import RouterAPIClient, RouterAPIError

st.set_page_config(page_title="Budget & Cache - LLM Router", layout="wide")


def get_client() -> RouterAPIClient:
    default_url = os.getenv("ROUTER_API_URL", "http://localhost:8000")
    api_url = st.sidebar.text_input(
        "Backend URL", value=st.session_state.get("api_url", default_url)
    )
    st.session_state["api_url"] = api_url
    return RouterAPIClient(base_url=api_url)


st.title("Budget and Cache")
client = get_client()

st.subheader("Global Budget Usage")
try:
    usage = client.get_budget_usage()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Configured Budget", str(usage["configured_budget"]))
    c2.metric("Current Spending", str(usage["current_spending"]))
    c3.metric("Reserved Amount", str(usage["reserved_amount"]))
    c4.metric("Remaining Balance", str(usage["remaining_budget"]))

    c5, c6, c7 = st.columns(3)
    c5.metric("Period", usage["period"])
    c6.metric("Consumed (%)", f"{usage['percentage_consumed']}%")
    c7.metric("Enabled", "Yes" if usage["enabled"] else "No")
except RouterAPIError as exc:
    if exc.status_code == 404:
        st.info("No global budget configured yet. Use the form below to configure one.")
    else:
        st.error(f"Could not fetch budget usage: {exc}")

st.subheader("Update Budget Configuration")
with st.form("budget_form"):
    limit = st.number_input("Budget Limit", min_value=0.0, value=5.0, step=0.5, format="%.6f")
    period = st.selectbox("Period", options=["daily", "monthly"], index=0)
    enabled = st.checkbox("Enabled", value=True)
    submitted = st.form_submit_button("Save Budget")

if submitted:
    try:
        updated = client.upsert_budget({"limit": limit, "period": period, "enabled": enabled})
        st.success(
            f"Budget saved: {updated['limit']} ({updated['period']}, enabled={updated['enabled']})"
        )
        st.rerun()
    except RouterAPIError as exc:
        st.error(f"Failed to update budget: {exc}")

st.divider()
st.subheader("Cache Maintenance")
if st.button("Clean Up Expired Cache Entries"):
    try:
        res = client.cleanup_cache()
        st.success(f"Deleted expired entries: {res['deleted_entries']}")
    except RouterAPIError as exc:
        st.error(f"Cache cleanup failed: {exc}")
