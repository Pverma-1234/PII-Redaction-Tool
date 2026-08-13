"""
app.py — Streamlit UI for the PII Redaction Tool.

Features:
  • Accepts arbitrary .docx file uploads.
  • Caches spaCy detector models for fast response times.
  • Processes redaction in isolated temporary directories.
  • Displays a privacy-preserving summary dashboard (counts & charts, no raw PII exposed).
  • Provides one-click download for the redacted DOCX file.
"""

import os
import tempfile
import time
import streamlit as st

# Configure page layout and style
st.set_page_config(
    page_title="PII Redaction Studio",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Apply custom CSS for modern styling
st.markdown(
    """
    <style>
    .main-title {
        font-size: 2.4rem;
        font-weight: 700;
        background: linear-gradient(135deg, #1E88E5 0%, #42A5F5 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.2rem;
    }
    .sub-title {
        font-size: 1.1rem;
        color: #555555;
        margin-bottom: 1.8rem;
    }
    .metric-card {
        background-color: #F8F9FA;
        border-radius: 10px;
        padding: 1.2rem;
        border-left: 5px solid #1E88E5;
        box-shadow: 0 2px 4px rgba(0,0,0,0.05);
    }
    .privacy-badge {
        background-color: #E8F5E9;
        color: #2E7D32;
        padding: 0.4rem 0.8rem;
        border-radius: 20px;
        font-weight: 600;
        font-size: 0.85rem;
        display: inline-block;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Imports from core engine
import config
from src.detector import PIIDetector, detect_and_summarize
from src.faker_registry import FakerRegistry
from src.redactor import redact_docx, RedactionReport


@st.cache_resource
def load_detector(model_name: str) -> PIIDetector:
    """Cache the spaCy detector model across user sessions."""
    return PIIDetector(spacy_model=model_name)


def main():
    st.markdown('<div class="main-title">🛡️ PII Redaction Studio</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-title">Enterprise-grade document sanitization & privacy-preserving redaction for Microsoft Word (.docx) documents.</div>',
        unsafe_allow_html=True,
    )

    # -----------------------------------------------------------------------
    # Sidebar Configuration
    # -----------------------------------------------------------------------
    st.sidebar.header("⚙️ Configuration")

    model_choice = st.sidebar.selectbox(
        "spaCy NLP Model",
        options=["en_core_web_sm", "en_core_web_md", "en_core_web_lg"],
        index=0,
        help="Select the spaCy language model size. 'sm' is fast & lightweight; 'lg' provides maximum entity coverage.",
    )

    faker_seed = st.sidebar.number_input(
        "Synthetic Faker Seed",
        min_value=1,
        max_value=999999,
        value=config.FAKER_SEED,
        step=1,
        help="Seed for reproducible synthetic replacement generation.",
    )

    st.sidebar.markdown("---")
    st.sidebar.markdown(
        '<div class="privacy-badge">🔒 Privacy Guarantee</div>',
        unsafe_allow_html=True,
    )
    st.sidebar.info(
        "Uploaded documents are processed entirely in-memory / temporary session storage "
        "and are never committed, logged, or exposed."
    )

    # -----------------------------------------------------------------------
    # File Uploader
    # -----------------------------------------------------------------------
    uploaded_file = st.file_uploader(
        "Upload a Word Document (.docx)",
        type=["docx"],
        help="Select any Microsoft Word document to sanitize PII (PERSON, ORG, ADDRESS, EMAIL, PHONE, SSN, CREDIT_CARD, DOB, IP).",
    )

    if not uploaded_file:
        st.info("👆 Upload a `.docx` file above to start automated PII detection & redaction.")
        
        # Show supported categories showcase
        st.markdown("### 📋 Supported PII Categories")
        cats_col1, cats_col2, cats_col3 = st.columns(3)
        with cats_col1:
            st.markdown("• **PERSON**: Full Names & Titles")
            st.markdown("• **EMAIL**: Electronic Mail Addresses")
            st.markdown("• **PHONE**: Indian & International Numbers")
        with cats_col2:
            st.markdown("• **ORG**: Companies & Institutions")
            st.markdown("• **ADDRESS**: Postal & Office Locations")
            st.markdown("• **DOB**: Birth Dates & Identifiers")
        with cats_col3:
            st.markdown("• **SSN**: Social Security Numbers")
            st.markdown("• **CREDIT_CARD**: Luhn-validated Card Numbers")
            st.markdown("• **IP**: IPv4 / IPv6 Addresses")
        return

    # Document details
    file_size_kb = len(uploaded_file.getvalue()) / 1024
    st.success(f"Uploaded: **{uploaded_file.name}** ({file_size_kb:.1f} KB)")

    # -----------------------------------------------------------------------
    # Processing Action
    # -----------------------------------------------------------------------
    if st.button("🚀 Process & Redact Document", type="primary"):
        with st.spinner(f"Loading NLP detector ('{model_choice}') and processing document..."):
            t0 = time.time()
            try:
                detector = load_detector(model_choice)
            except Exception as e:
                st.error(f"Failed to load spaCy model '{model_choice}': {e}")
                st.info("Ensure the model is installed, e.g., `python -m spacy download en_core_web_sm`")
                return

            registry = FakerRegistry(seed=int(faker_seed))

            # Isolated temporary directory execution
            with tempfile.TemporaryDirectory() as tmpdir:
                input_path = os.path.join(tmpdir, "uploaded_input.docx")
                output_path = os.path.join(tmpdir, "redacted_output.docx")

                with open(input_path, "wb") as f:
                    f.write(uploaded_file.getvalue())

                # Run DOCX redaction
                report: RedactionReport = redact_docx(
                    input_path=input_path,
                    output_path=output_path,
                    detector=detector,
                    registry=registry,
                )
                elapsed = time.time() - t0

                # Read redacted file bytes for download
                with open(output_path, "rb") as f:
                    redacted_bytes = f.read()

        st.balloons()
        st.markdown("---")
        st.markdown(f"### 🎉 Redaction Complete ({elapsed:.2f} seconds)")

        # -------------------------------------------------------------------
        # Summary Dashboard (Privacy Preserving)
        # -------------------------------------------------------------------
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total PII Redacted", report.total_matches)
        m2.metric("Paragraphs Sanitized", report.paragraphs_modified)
        m3.metric("Table Cells Sanitized", report.table_cells_modified)
        m4.metric("Fake Replacements Cached", registry.cache_size())

        st.markdown("### 📊 Redaction Breakdown by Category")
        if report.by_category:
            col_chart, col_table = st.columns([3, 2])
            with col_chart:
                st.bar_chart(report.by_category)
            with col_table:
                st.dataframe(
                    [{"Category": cat, "Redacted Count": count} for cat, count in sorted(report.by_category.items())],
                    use_container_width=True,
                    hide_index=True,
                )
        else:
            st.info("No PII instances were detected in this document.")

        # -------------------------------------------------------------------
        # Download Button
        # -------------------------------------------------------------------
        base_name = os.path.splitext(uploaded_file.name)[0]
        out_filename = f"{base_name}_redacted.docx"

        st.markdown("---")
        st.markdown("### 📥 Download Redacted Document")
        st.download_button(
            label=f"⬇️ Download {out_filename}",
            data=redacted_bytes,
            file_name=out_filename,
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            type="primary",
        )


if __name__ == "__main__":
    main()
