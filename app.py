import streamlit as st
import pandas as pd
from datetime import datetime
import io
import re

st.set_page_config(page_title="Lender & Program Search", layout="wide")

# ----------------------------
# Helpers
# ----------------------------
US_STATES = [
    "AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN","IA","KS","KY","LA","ME","MD",
    "MA","MI","MN","MS","MO","MT","NE","NV","NH","NJ","NM","NY","NC","ND","OH","OK","OR","PA","RI","SC",
    "SD","TN","TX","UT","VT","VA","WA","WV","WI","WY","DC"
]

def _clean_list(s: str):
    if not isinstance(s, str) or not s.strip():
        return []
    parts = re.split(r"[,\s;]+", s.strip().upper())
    return [p for p in parts if p]

def state_allowed(state: str, allowed: str, excluded: str) -> bool:
    """allowed: 'ALL' or comma list; excluded: optional comma list"""
    if not state:
        return True
    state = state.upper().strip()
    exc = set(_clean_list(excluded))
    if state in exc:
        return False

    if not isinstance(allowed, str) or not allowed.strip():
        return True  # if blank, treat as allowed
    al = allowed.strip().upper()
    if al == "ALL":
        return True
    allow_set = set(_clean_list(allowed))
    return state in allow_set if allow_set else True

def to_float(x):
    try:
        if x is None:
            return None
        if isinstance(x, str) and x.strip() == "":
            return None
        return float(x)
    except Exception:
        return None

def contains_keyword(row: pd.Series, kw: str) -> bool:
    if not kw or not kw.strip():
        return True
    kw = kw.strip().lower()
    text_fields = []
    for col in row.index:
        if isinstance(row[col], str):
            text_fields.append(row[col])
    blob = " ".join(text_fields).lower()
    return kw in blob

def ensure_columns(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    for c in cols:
        if c not in df.columns:
            df[c] = None
    return df[cols]

# ----------------------------
# Data model (stored in-session; import/export as CSV)
# ----------------------------
LENDER_COLS = [
    "lender_id", "lender_name", "website", "main_contact", "email", "phone",
    "notes"
]

PROGRAM_COLS = [
    "program_id", "lender_id", "program_name", "program_type",
    "property_types", "states_allowed", "states_excluded",
    "loan_min", "loan_max",
    "rate_min", "rate_max",
    "ltv_max", "ltc_max", "arv_max",
    "dscr_min", "fico_min",
    "term_months", "io_months",
    "recourse", "prepay", "fees",
    "close_speed_days",
    "rehab_allowed", "rehab_max",
    "cashout_allowed",
    "notes"
]

def seed_data():
    lenders = pd.DataFrame([{
        "lender_id": "L-0001",
        "lender_name": "Sample Bank",
        "website": "https://example.com",
        "main_contact": "John Doe",
        "email": "john@example.com",
        "phone": "555-555-5555",
        "notes": "Example lender. Replace with your data."
    }])
    programs = pd.DataFrame([{
        "program_id": "P-0001",
        "lender_id": "L-0001",
        "program_name": "Bridge – Multifamily",
        "program_type": "Bridge",
        "property_types": "Multifamily, Mixed-Use",
        "states_allowed": "NY,NJ,CT,FL",
        "states_excluded": "",
        "loan_min": 1000000,
        "loan_max": 25000000,
        "rate_min": 9.5,
        "rate_max": 12.5,
        "ltv_max": 75,
        "ltc_max": 80,
        "arv_max": 70,
        "dscr_min": 1.0,
        "fico_min": 680,
        "term_months": 24,
        "io_months": 24,
        "recourse": "Partial",
        "prepay": "3-2-1",
        "fees": "1.0% orig + legal/3rd party",
        "close_speed_days": 21,
        "rehab_allowed": "Yes",
        "rehab_max": "Up to 30% of cost",
        "cashout_allowed": "No",
        "notes": "Sample program. Replace with your data."
    }])
    return ensure_columns(lenders, LENDER_COLS), ensure_columns(programs, PROGRAM_COLS)

if "lenders" not in st.session_state or "programs" not in st.session_state:
    st.session_state.lenders, st.session_state.programs = seed_data()

# ----------------------------
# UI
# ----------------------------
st.title("Lender & Program Search (Browser Version)")

tab_search, tab_add, tab_import = st.tabs(["🔎 Search", "➕ Add / Edit", "📥 Import / Export"])

# ----------------------------
# SEARCH TAB
# ----------------------------
with tab_search:
    st.subheader("Search Programs")

    # Filters
    colA, colB, colC, colD = st.columns(4)

    with colA:
        state = st.selectbox("State", [""] + US_STATES, index=0)
        program_type = st.selectbox("Program Type", ["", "Bridge", "DSCR", "SBA", "Construction", "Perm", "Agency", "CMBS", "Hard Money", "Other"], index=0)
        property_type = st.text_input("Property Type (keyword)", placeholder="e.g., mixed-use, multifamily, retail")

    with colB:
        loan_amt = st.number_input("Loan Amount ($)", min_value=0, value=0, step=100000)
        desired_ltv = st.number_input("Desired LTV (%)", min_value=0.0, max_value=100.0, value=0.0, step=1.0)
        desired_dscr = st.number_input("Minimum DSCR you have", min_value=0.0, value=0.0, step=0.05)

    with colC:
        max_rate = st.number_input("Max Rate (%) you’ll accept", min_value=0.0, value=0.0, step=0.25)
        recourse = st.selectbox("Recourse", ["", "No", "Partial", "Yes"], index=0)
        io_required = st.selectbox("Interest Only Required?", ["", "Yes", "No"], index=0)

    with colD:
        prepay = st.text_input("Prepay (keyword)", placeholder="e.g., defeasance, stepdown, 5-4-3-2-1")
        close_speed = st.number_input("Need to close within (days)", min_value=0, value=0, step=1)
        keyword = st.text_input("Keyword search", placeholder="Search across lender/program notes")

    # Build joined view
    lenders = st.session_state.lenders.copy()
    programs = st.session_state.programs.copy()

    # Normalize numeric columns
    num_cols = ["loan_min","loan_max","rate_min","rate_max","ltv_max","ltc_max","arv_max","dscr_min","fico_min","term_months","io_months","close_speed_days"]
    for c in num_cols:
        if c in programs.columns:
            programs[c] = pd.to_numeric(programs[c], errors="coerce")

    joined = programs.merge(lenders, on="lender_id", how="left", suffixes=("", "_lender"))

    # Apply filters
    mask = pd.Series([True] * len(joined))

    if state:
        mask &= joined.apply(lambda r: state_allowed(state, r.get("states_allowed", ""), r.get("states_excluded", "")), axis=1)

    if program_type:
        mask &= joined["program_type"].fillna("").str.lower().eq(program_type.lower())

    if property_type.strip():
        pt = property_type.strip().lower()
        mask &= joined["property_types"].fillna("").str.lower().str.contains(re.escape(pt), regex=True)

    if loan_amt and loan_amt > 0:
        mask &= (joined["loan_min"].isna() | (joined["loan_min"] <= loan_amt)) & (joined["loan_max"].isna() | (joined["loan_max"] >= loan_amt))

    if desired_ltv and desired_ltv > 0:
        mask &= joined["ltv_max"].isna() | (joined["ltv_max"] >= desired_ltv)

    if desired_dscr and desired_dscr > 0:
        # If program requires DSCR <= what borrower has, it's OK
        mask &= joined["dscr_min"].isna() | (joined["dscr_min"] <= desired_dscr)

    if max_rate and max_rate > 0:
        # Prefer programs whose max rate <= your max
        mask &= joined["rate_max"].isna() | (joined["rate_max"] <= max_rate)

    if recourse:
        mask &= joined["recourse"].fillna("").str.lower().eq(recourse.lower())

    if io_required:
        if io_required == "Yes":
            mask &= joined["io_months"].fillna(0) > 0
        else:
            mask &= joined["io_months"].fillna(0) == 0

    if prepay.strip():
        pr = prepay.strip().lower()
        mask &= joined["prepay"].fillna("").str.lower().str.contains(re.escape(pr), regex=True)

    if close_speed and close_speed > 0:
        mask &= joined["close_speed_days"].isna() | (joined["close_speed_days"] <= close_speed)

    if keyword.strip():
        mask &= joined.apply(lambda r: contains_keyword(r, keyword), axis=1)

    results = joined.loc[mask].copy()

    # Score + sort (simple match scoring)
    def score_row(r):
        s = 0
        if state and state_allowed(state, r.get("states_allowed",""), r.get("states_excluded","")):
            s += 2
        if program_type and str(r.get("program_type","")).lower() == program_type.lower():
            s += 2
        if loan_amt and loan_amt > 0:
            if (pd.isna(r["loan_min"]) or r["loan_min"] <= loan_amt) and (pd.isna(r["loan_max"]) or r["loan_max"] >= loan_amt):
                s += 2
        if max_rate and max_rate > 0 and (pd.isna(r["rate_max"]) or r["rate_max"] <= max_rate):
            s += 1
        if desired_ltv and desired_ltv > 0 and (pd.isna(r["ltv_max"]) or r["ltv_max"] >= desired_ltv):
            s += 1
        if desired_dscr and desired_dscr > 0 and (pd.isna(r["dscr_min"]) or r["dscr_min"] <= desired_dscr):
            s += 1
        return s

    if len(results) > 0:
        results["match_score"] = results.apply(score_row, axis=1)
        results = results.sort_values(by=["match_score", "lender_name", "program_name"], ascending=[False, True, True])

    st.caption(f"Matches: {len(results)}")

    show_cols = [
        "lender_name", "program_name", "program_type",
        "states_allowed", "states_excluded",
        "loan_min", "loan_max",
        "rate_min", "rate_max",
        "ltv_max", "ltc_max", "arv_max",
        "dscr_min",
        "term_months", "io_months",
        "recourse", "prepay",
        "fees", "close_speed_days",
        "property_types",
        "main_contact", "email", "phone",
        "notes"
    ]
    show_cols = [c for c in show_cols if c in results.columns]

    st.dataframe(results[show_cols], use_container_width=True, hide_index=True)

# ----------------------------
# ADD / EDIT TAB
# ----------------------------
with tab_add:
    st.subheader("Add / Edit Lenders & Programs (stored in session — use Export to save)")

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("### Add Lender")
        with st.form("add_lender", clear_on_submit=True):
            lender_name = st.text_input("Lender Name *")
            website = st.text_input("Website")
            main_contact = st.text_input("Main Contact")
            email = st.text_input("Email")
            phone = st.text_input("Phone")
            notes = st.text_area("Notes")

            submitted = st.form_submit_button("Add Lender")
            if submitted:
                if not lender_name.strip():
                    st.error("Lender Name is required.")
                else:
                    lenders = st.session_state.lenders
                    next_id = f"L-{len(lenders)+1:04d}"
                    new_row = {
                        "lender_id": next_id,
                        "lender_name": lender_name.strip(),
                        "website": website.strip(),
                        "main_contact": main_contact.strip(),
                        "email": email.strip(),
                        "phone": phone.strip(),
                        "notes": notes.strip(),
                    }
                    st.session_state.lenders = pd.concat([lenders, pd.DataFrame([new_row])], ignore_index=True)
                    st.success(f"Added lender {lender_name} ({next_id})")

        st.markdown("### Current Lenders")
        st.dataframe(st.session_state.lenders, use_container_width=True, hide_index=True)

    with col2:
        st.markdown("### Add Program")
        lenders = st.session_state.lenders
        lender_options = dict(zip(lenders["lender_name"], lenders["lender_id"]))

        with st.form("add_program", clear_on_submit=True):
            lender_pick = st.selectbox("Lender *", list(lender_options.keys()))
            program_name = st.text_input("Program Name *")
            program_type = st.selectbox("Program Type *", ["Bridge","DSCR","SBA","Construction","Perm","Agency","CMBS","Hard Money","Other"])

            property_types = st.text_input("Property Types", placeholder="e.g., Multifamily, Mixed-Use, SFR")
            states_allowed = st.text_input("States Allowed", placeholder="ALL or NY,NJ,FL ...")
            states_excluded = st.text_input("States Excluded", placeholder="Optional: CA,TX ...")

            loan_min = st.text_input("Loan Min ($)", placeholder="e.g., 1000000")
            loan_max = st.text_input("Loan Max ($)", placeholder="e.g., 25000000")
            rate_min = st.text_input("Rate Min (%)", placeholder="e.g., 9.5")
            rate_max = st.text_input("Rate Max (%)", placeholder="e.g., 12.5")

            ltv_max = st.text_input("LTV Max (%)", placeholder="e.g., 75")
            ltc_max = st.text_input("LTC Max (%)", placeholder="e.g., 80")
            arv_max = st.text_input("ARV Max (%)", placeholder="e.g., 70")

            dscr_min = st.text_input("Min DSCR", placeholder="e.g., 1.00")
            fico_min = st.text_input("Min FICO", placeholder="e.g., 680")

            term_months = st.text_input("Term (months)", placeholder="e.g., 24")
            io_months = st.text_input("IO (months)", placeholder="e.g., 24")

            recourse = st.selectbox("Recourse", ["No","Partial","Yes"])
            prepay = st.text_input("Prepay", placeholder="e.g., 3-2-1, defeasance, stepdown")
            fees = st.text_input("Fees", placeholder="e.g., 1% orig + legal/3rd party")
            close_speed_days = st.text_input("Close speed (days)", placeholder="e.g., 21")

            rehab_allowed = st.selectbox("Rehab Allowed?", ["No","Yes"])
            rehab_max = st.text_input("Rehab Max", placeholder="e.g., Up to 30% of cost")
            cashout_allowed = st.selectbox("Cash-out Allowed?", ["No","Yes"])

            notes = st.text_area("Notes")

            submitted_p = st.form_submit_button("Add Program")
            if submitted_p:
                if not program_name.strip():
                    st.error("Program Name is required.")
                else:
                    programs = st.session_state.programs
                    next_id = f"P-{len(programs)+1:04d}"
                    new_row = {
                        "program_id": next_id,
                        "lender_id": lender_options[lender_pick],
                        "program_name": program_name.strip(),
                        "program_type": program_type,
                        "property_types": property_types.strip(),
                        "states_allowed": states_allowed.strip() if states_allowed.strip() else "ALL",
                        "states_excluded": states_excluded.strip(),
                        "loan_min": to_float(loan_min),
                        "loan_max": to_float(loan_max),
                        "rate_min": to_float(rate_min),
                        "rate_max": to_float(rate_max),
                        "ltv_max": to_float(ltv_max),
                        "ltc_max": to_float(ltc_max),
                        "arv_max": to_float(arv_max),
                        "dscr_min": to_float(dscr_min),
                        "fico_min": to_float(fico_min),
                        "term_months": to_float(term_months),
                        "io_months": to_float(io_months),
                        "recourse": recourse,
                        "prepay": prepay.strip(),
                        "fees": fees.strip(),
                        "close_speed_days": to_float(close_speed_days),
                        "rehab_allowed": rehab_allowed,
                        "rehab_max": rehab_max.strip(),
                        "cashout_allowed": cashout_allowed,
                        "notes": notes.strip(),
                    }
                    st.session_state.programs = pd.concat([programs, pd.DataFrame([new_row])], ignore_index=True)
                    st.success(f"Added program {program_name} ({next_id})")

        st.markdown("### Current Programs")
        st.dataframe(st.session_state.programs, use_container_width=True, hide_index=True)

# ----------------------------
# IMPORT / EXPORT TAB
# ----------------------------
with tab_import:
    st.subheader("Import / Export (this is how you SAVE your data)")

    c1, c2 = st.columns(2)

    with c1:
        st.markdown("### Export")
        lenders_csv = st.session_state.lenders.to_csv(index=False).encode("utf-8")
        programs_csv = st.session_state.programs.to_csv(index=False).encode("utf-8")

        st.download_button("⬇️ Download lenders.csv", lenders_csv, file_name="lenders.csv", mime="text/csv")
        st.download_button("⬇️ Download programs.csv", programs_csv, file_name="programs.csv", mime="text/csv")

        st.info("Tip: Export after you add a bunch of lenders/programs, so you don’t lose them.")

    with c2:
        st.markdown("### Import")
        up_l = st.file_uploader("Upload lenders.csv", type=["csv"], key="uplenders")
        up_p = st.file_uploader("Upload programs.csv", type=["csv"], key="upprograms")

        if st.button("Import now"):
            if up_l is not None:
                df_l = pd.read_csv(up_l)
                st.session_state.lenders = ensure_columns(df_l, LENDER_COLS)
            if up_p is not None:
                df_p = pd.read_csv(up_p)
                st.session_state.programs = ensure_columns(df_p, PROGRAM_COLS)
            st.success("Imported! Go back to Search / Add tabs.")

    st.markdown("---")
    st.markdown("### Reset (start fresh)")
    if st.button("Reset to sample data"):
        st.session_state.lenders, st.session_state.programs = seed_data()
        st.warning("Reset done.")
