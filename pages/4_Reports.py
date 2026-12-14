"""
VoltRide Daily Management Reports Page — Generate on demand, view Markdown, download PDF.
"""

from pathlib import Path
import streamlit as st

from core import config, db, reporting

st.set_page_config(page_title="VoltRide Reports", page_icon="📄", layout="wide")

db.init_db()

st.title("📄 Management Reports (Markdown & PDF)")

col_btn, col_info = st.columns([1.5, 3])
with col_btn:
    if st.button("📝 Generate Today's Report Now", type="primary", use_container_width=True):
        with st.spinner("Computing SQL metrics, generating LLM insights, and exporting PDF..."):
            res = reporting.generate_and_save_report()
        st.success(
            f"Saved `{Path(res['md_path']).name}` & `{Path(res['pdf_path']).name}` "
            f"(Delivery: {res['delivery']})"
        )
        st.rerun()

with col_info:
    st.caption(
        "Reports are stored in `/reports/YYYY-MM-DD.{md,pdf}` and automatically generated daily at 20:05 via APScheduler."
    )

st.divider()

config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
md_files = sorted(config.REPORTS_DIR.glob("*.md"), reverse=True)

if not md_files:
    st.info("No reports generated yet. Click **Generate Today's Report Now** above.")
else:
    selected_name = st.selectbox("Select Report Date", [f.name for f in md_files])
    md_path = config.REPORTS_DIR / selected_name
    pdf_path = config.REPORTS_DIR / selected_name.replace(".md", ".pdf")

    d1, d2 = st.columns(2)
    with d1:
        st.download_button(
            "⬇️ Download Markdown (.md)",
            data=md_path.read_bytes(),
            file_name=md_path.name,
            mime="text/markdown",
            use_container_width=True,
        )
    with d2:
        if pdf_path.exists():
            st.download_button(
                "⬇️ Download PDF (.pdf)",
                data=pdf_path.read_bytes(),
                file_name=pdf_path.name,
                mime="application/pdf",
                use_container_width=True,
            )

    st.markdown("---")
    st.markdown(md_path.read_text(encoding="utf-8"))
