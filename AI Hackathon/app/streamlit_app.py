import json
import os
import sys
import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.engine import GrievanceRouter
from src.generate_data import WARDS, generate_dataset
from src.preprocess import mask_pii
from src.train_evaluate import run_training_and_eval

st.set_page_config(
    page_title="PS-17 | Citizen Grievance Smart Router — Team InfinitIQ",
    page_icon="🏛️",
    layout="wide",
)


@st.cache_resource
def load_assets():
    if not os.path.exists("data/grievances_dataset.csv"):
        generate_dataset()
    if not os.path.exists("models/grievance_router.pkl") or not os.path.exists("docs/test_report.json"):
        run_training_and_eval()
    df = pd.read_csv("data/grievances_dataset.csv")
    router = GrievanceRouter.load("models/grievance_router.pkl")
    with open("docs/test_report.json", "r", encoding="utf-8") as f:
        report = json.load(f)
    return df, router, report


df, router, report = load_assets()

st.title("🏛️ District Citizen Grievance Classification & Smart Routing")
st.caption("PS-17 | Team InfinitIQ (RC-02) — Ravindra College of Engineering for Women | CPU-Only AI Engine")

tab1, tab2, tab3, tab4 = st.tabs(
    [
        "📝 Live Citizen Portal & Routing",
        "📊 Public SLA & Hotspot Dashboard",
        "📈 Model Evaluation vs Baseline",
        "📑 Weekly Official Brief",
    ]
)

with tab1:
    st.subheader("Submit a Grievance (Supports English, Telugu & Code-Mixed Text)")
    col_in, col_out = st.columns([1.05, 1.15], gap="large")

    sample_complaints = {
        "Custom Input": "",
        "Code-Mixed Water Leak": "Ma Ward 4 lo 3 days nundi drinking neellu ravatledu, pipe leakage kuda undi. Call 9876543210.",
        "Critical Live Wire Hazard": "Broken live electric wire hanging near Ward 11 school gate, high shock risk for children!",
        "Telugu Drainage & Mosquitoes": "Ward 7 వీధిలో డ్రైనేజీ పొంగిపోతోంది, దోమలు విపరీతంగా పెరిగాయి.",
        "Road Pothole Accident Risk": "Deep guntalu potholes on main road at Ward 15 causing bike accidents every night.",
    }

    with col_in:
        preset = st.selectbox("Try a sample complaint or type your own:", list(sample_complaints.keys()))
        ward_choice = st.selectbox("Select Ward / Area:", [w[0] for w in WARDS], index=1)
        user_text = st.text_area(
            "Complaint Description:",
            value=sample_complaints[preset],
            height=135,
            placeholder="Describe civic issue in English, Telugu, or Telugu-English...",
        )
        submit_btn = st.button("Classify, Score & Route Grievance", type="primary", use_container_width=True)

    with col_out:
        if submit_btn and user_text.strip():
            result = router.predict(user_text, ward_choice)

            m1, m2, m3 = st.columns(3)
            m1.metric("Routed Department", result["department"], f"Conf: {result['confidence']*100:.1f}%")
            m2.metric("Sub-Category", result["sub_category"])
            m3.metric("Urgency Score", f"{result['urgency_score']}/100", f"{result['priority_tier']} (SLA {result['sla_hours']}h)")

            st.markdown("**🔍 Routing Explanation (Top Contributing Key Phrases):**")
            if result["key_phrases"]:
                st.write(", ".join([f"`{kw}`" for kw in result["key_phrases"]]))
            else:
                st.write("`general civic vocabulary match`")

            if result["is_duplicate"]:
                st.warning(f"⚠️ Potential Duplicate Issue Detected ({len(result['duplicates'])} similar active ticket(s) in cluster)")
                st.dataframe(pd.DataFrame(result["duplicates"]), use_container_width=True, hide_index=True)
            else:
                st.success("✅ Unique Issue Verified — New Ticket Dispatched to Department Queue")

            st.markdown("**📩 Auto-Acknowledgement (Bilingual — English & Telugu):**")
            ack_block = f"**English:** {result['ack_english']}\n\n**తెలుగు:** {result['ack_telugu']}"
            st.info(ack_block)
            st.caption(f"Privacy Guardrail Applied (Public Log View): `{result['masked_text']}`")
        else:
            st.info("Enter or select a grievance on the left and click **Classify, Score & Route Grievance**.")

with tab2:
    st.subheader("Public District SLA & Recurring Hotspot Monitor (PII Redacted)")
    public_df = df.copy()
    public_df["public_summary"] = public_df["complaint_text"].apply(mask_pii)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total Active Grievances", len(public_df))
    k2.metric("Critical / High Urgency", int((public_df["urgency_score"] >= 70).sum()))
    k3.metric("SLA Compliance Rate", f"{(public_df['status'] != 'Overdue').mean()*100:.1f}%")
    k4.metric("Avg Resolution Time", f"{public_df['simulated_resolution_hours'].mean():.1f} hrs")

    c1, c2 = st.columns(2)
    with c1:
        dept_counts = public_df.groupby(["department", "status"]).size().reset_index(name="count")
        fig_dept = px.bar(
            dept_counts,
            x="department",
            y="count",
            color="status",
            barmode="group",
            title="Department-Wise SLA Status Breakdown",
        )
        st.plotly_chart(fig_dept, use_container_width=True)

    with c2:
        ward_counts = public_df.groupby(["ward", "lat", "lon"], as_index=False).agg(
            complaints=("complaint_id", "count"),
            avg_urgency=("urgency_score", "mean"),
        )
        fig_map = px.scatter_mapbox(
            ward_counts,
            lat="lat",
            lon="lon",
            size="complaints",
            color="avg_urgency",
            hover_name="ward",
            zoom=11,
            mapbox_style="open-street-map",
            title="Ward-Level Recurring Issue Hotspot Map",
        )
        st.plotly_chart(fig_map, use_container_width=True)

    st.markdown("**Recent Public Grievance Feed (Zero Personal Details Displayed):**")
    st.dataframe(
        public_df[["complaint_id", "ward", "department", "sub_category", "urgency_score", "sla_hours", "status", "public_summary"]].head(15),
        use_container_width=True,
        hide_index=True,
    )

with tab3:
    st.subheader("Benchmark Evaluation Report (CPU Test Set)")
    e1, e2, e3 = st.columns(3)
    e1.metric(
        "Routing Macro-F1",
        f"{report['model_routing_macro_f1']:.3f}",
        f"+{report['model_routing_macro_f1'] - report['baseline_routing_macro_f1']:.3f} vs Baseline",
    )
    e2.metric("Duplicate Detection Precision", f"{report['duplicate_detection_precision']*100:.1f}%")
    e3.metric(
        "Avg Simulated Resolution Time",
        f"{report['smart_routed_avg_resolution_hours']} hrs",
        f"-{report['resolution_time_reduction_pct']}% faster than FIFO",
    )
    st.json(report)

with tab4:
    st.subheader("Auto-Generated Weekly Summary for District Collector & Officials")
    top_dept = df["department"].value_counts().idxmax()
    top_ward = df["ward"].value_counts().idxmax()
    overdue_cnt = int((df["status"] == "Overdue").sum())
    weekly_text = (
        "WEEKLY CIVIC GRIEVANCE INTELLIGENCE REPORT — DISTRICT ADMINISTRATION\n"
        "Generated Automatically by PS-17 Smart Routing Engine (Team InfinitIQ)\n\n"
        f"1. Total Grievances Processed: {len(df)}\n"
        f"2. Highest Volume Department: {top_dept} ({df['department'].value_counts().max()} tickets)\n"
        f"3. Top Hotspot Ward Requiring Field Audit: {top_ward}\n"
        f"4. Overdue SLA Escalations Requiring Immediate Review: {overdue_cnt} tickets\n"
        f"5. Recommended Action: Deploy preventive maintenance & fogging teams to {top_ward} and prioritize CRITICAL safety/health alerts (SLA <= 6 hrs).\n"
    )
    st.text_area("Official Weekly Brief:", value=weekly_text, height=230)
    st.download_button(
        "Download Weekly Official Report (.txt)",
        data=weekly_text,
        file_name="weekly_official_grievance_report.txt",
        mime="text/plain",
    )
