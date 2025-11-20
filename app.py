import streamlit as st
import google.generativeai as genai
import json
import os
import time
from datetime import timedelta

# --- PAGE CONFIG ---
st.set_page_config(page_title="Business Case Buddy", layout="wide")

# --- AUTHENTICATION & SETUP ---
# We retrieve the API Key from Streamlit's Secure Vault (st.secrets)
try:
    api_key = st.secrets["GEMINI_API_KEY"]
except:
    # Fallback for local testing if secrets.toml isn't set up,
    # but for GitHub, we rely on Secrets.
    st.warning("Secrets not found. Checking local environment...")
    # You can uncomment the line below for local testing if needed,
    # but DON'T commit it to GitHub:
    # api_key = "PASTE_KEY_HERE_ONLY_FOR_LOCAL_TESTING"
    st.stop()

genai.configure(api_key=api_key)

# --- CONSTANTS ---
# Ensure you upload the PDF to GitHub with EXACTLY this name:
PDF_FILENAME = "GreenBook.pdf"
CACHE_ID_KEY = "green_book_cache_id_v3"


# --- CACHE MANAGER (The Self-Healing Logic) ---
def ensure_cache_exists():
    """
    Checks if a valid cache exists. If not, creates one using Gemini 3.0.
    """
    # 1. Check session state
    if CACHE_ID_KEY in st.session_state:
        return st.session_state[CACHE_ID_KEY]

    # 2. Create new cache
    with st.spinner(f"Initializing Gemini 3.0 Knowledge Base with {PDF_FILENAME}..."):
        try:
            # Upload file
            green_book_file = genai.upload_file(path=PDF_FILENAME)

            # Wait for processing
            while green_book_file.state.name == "PROCESSING":
                time.sleep(2)
                green_book_file = genai.get_file(green_book_file.name)

            # Create Cache (TTL = 2 hours to save cost/tokens)
            cache = genai.caching.CachedContent.create(
                model="models/gemini-3-pro-preview",  # <--- THE 3.0 ENGINE
                display_name="green_book_production",
                system_instruction="You are an expert on the HM Treasury Green Book.",
                contents=[green_book_file],
                ttl=timedelta(minutes=120)
            )

            # Save ID to session
            st.session_state[CACHE_ID_KEY] = cache.name
            return cache.name

        except Exception as e:
            st.error(f"Failed to initialize AI. Error: {e}")
            st.stop()


# --- MAIN APP UI ---
st.title("🏛️ Business Case Buddy")
st.caption("Powered by Gemini 3.0 Pro • HM Treasury Green Book (2022)")
st.markdown("---")

# Ensure Cache exists before showing the uploader
cache_name = ensure_cache_exists()

uploaded_file = st.file_uploader("Upload Draft Business Case (PDF)", type=['pdf'])

if uploaded_file and st.button("Run Compliance & Quality Check"):
    with st.spinner("Gemini 3.0 is reading your document and cross-referencing the Green Book..."):

        try:
            # Save temp file
            with open("temp_user_doc.pdf", "wb") as f:
                f.write(uploaded_file.getbuffer())

            user_doc = genai.upload_file(path="temp_user_doc.pdf")

            # Connect to the Cache
            model = genai.GenerativeModel.from_cached_content(cached_content=cache_name)

            # PROMPT
            prompt = """
            You are an expert HM Treasury Green Book assessor.
            Analyze the attached Business Case against the cached Green Book.

            YOUR GOAL:
            Perform a dual-layer assessment:
            1. COMPLIANCE CHECK: Does it break a specific Green Book rule?
            2. QUALITY ADVISORY: Is the content logically weak, even if it technically exists?

            INSTRUCTIONS:
            Perform these 13 checks. Classify every finding as "COMPLIANCE" or "ADVISORY".

            STRATEGIC: 1. SMART Objectives (ROAMEF), 2. BAU/Counterfactual
            ECONOMIC: 3. Shortlist (Framework Filter), 4. Optimism Bias (Explicit %), 5. Value for Money (NPSV/BCR)
            COMMERCIAL: 6. Procurement Strategy, 7. Risk Allocation
            FINANCIAL: 8. Affordability, 9. Nominal Costs
            MANAGEMENT: 10. Governance (SRO), 11. Risk Register (4 Ts), 12. Evaluation Plan, 13. Milestones

            OUTPUT FORMAT:
            Return strictly valid JSON.
            {
              "scorecard": {
                "strategic": "Red/Amber/Green", "economic": "Red/Amber/Green", "commercial": "Red/Amber/Green", "financial": "Red/Amber/Green", "management": "Red/Amber/Green"
              },
              "findings": [
                {"dimension": "Strategic", "check": "SMART Objectives", "category": "COMPLIANCE", "status": "Fail", "note": "...", "ref": "..."}
              ]
            }
            IMPORTANT: Do not include markdown formatting (like ```json). Just return the raw JSON string.
            """

            response = model.generate_content([prompt, user_doc])
            clean_json = response.text.replace("```json", "").replace("```", "").strip()
            data = json.loads(clean_json)

            # --- DASHBOARD ---
            st.subheader("Overall Scorecard")
            cols = st.columns(5)
            dims = ["strategic", "economic", "commercial", "financial", "management"]
            for i, d in enumerate(dims):
                score = data['scorecard'].get(d, "N/A")
                with cols[i]:
                    st.metric(d.capitalize(), score)
                    if score == "Red":
                        st.error("Needs Attention")
                    elif score == "Green":
                        st.success("Good")
                    else:
                        st.warning("Review")

            st.divider()
            tab1, tab2 = st.tabs(["🛡️ Compliance Breaches", "💡 Quality Advisory"])

            with tab1:
                issues = [f for f in data.get('findings', []) if
                          f['category'] == "COMPLIANCE" and f['status'] != "Pass"]
                if not issues: st.success("No mandatory breaches.")
                for item in issues:
                    with st.expander(f"🔴 [{item['dimension'].upper()}] {item['check']}"):
                        st.error(item['note'])
                        st.caption(f"Ref: {item['ref']}")

            with tab2:
                issues = [f for f in data.get('findings', []) if f['category'] == "ADVISORY" and f['status'] != "Pass"]
                if not issues: st.info("No advisories.")
                for item in issues:
                    with st.expander(f"💡 [{item['dimension'].upper()}] {item['check']}"):
                        st.info(item['note'])
                        st.caption(f"Ref: {item['ref']}")

        except Exception as e:
            st.error(f"Error: {e}")