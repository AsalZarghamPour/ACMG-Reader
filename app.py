
import streamlit as st
import pandas as pd
import sqlite3
import json
import io
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

# =========================================================
# 1. APP CONFIGURATION
# =========================================================

st.set_page_config(
    page_title="ACMG Reader Pro",
    page_icon="🧬",
    layout="wide",
    initial_sidebar_state="expanded"
)

DB_NAME = "acmg_history.db"

CRITERIA_GROUPS = {
    "Very Strong Pathogenic": ["PVS1"],
    "Strong Pathogenic": ["PS1", "PS2", "PS3", "PS4"],
    "Moderate Pathogenic": ["PM1", "PM2", "PM3", "PM4", "PM5", "PM6"],
    "Supporting Pathogenic": ["PP1", "PP2", "PP3", "PP4"],
    "Stand-alone Benign": ["BA1"],
    "Strong Benign": ["BS1", "BS2", "BS3", "BS4"],
    "Supporting Benign": ["BP1", "BP2", "BP3", "BP4", "BP5", "BP7"]
}

ALL_CRITERIA = [
    criterion
    for group in CRITERIA_GROUPS.values()
    for criterion in group
]

# =========================================================
# 2. THEME
# =========================================================

st.markdown("""
<style>
:root {
    --purple: #7650A8;
    --deep: #211831;
    --lavender: #B99AE0;
    --background: #F8F6FC;
    --text: #29243A;
}

.stApp {
    background: var(--background);
    color: var(--text);
}

.block-container {
    max-width: 1400px;
    padding-top: 2rem;
    padding-bottom: 3rem;
}

section[data-testid="stSidebar"] {
    background: var(--deep);
}

section[data-testid="stSidebar"] * {
    color: #F5EEFF !important;
}

h1, h2, h3 {
    color: var(--deep) !important;
    font-weight: 750 !important;
}

.stButton > button {
    background: var(--purple);
    color: white;
    border: 0;
    border-radius: 10px;
    font-weight: 650;
    min-height: 42px;
}

.stButton > button:hover {
    background: #59377F;
    color: white;
}

div[data-testid="stMetric"] {
    background: white;
    border: 1px solid #E7DDF1;
    padding: 17px;
    border-radius: 14px;
}

div[data-testid="stExpander"] {
    background: white;
    border: 1px solid #E7DDF1;
    border-radius: 12px;
}

.stTextInput input, .stTextArea textarea {
    background: white !important;
    color: var(--text) !important;
    border-radius: 9px !important;
    border: 1px solid #DCCCEB !important;
}

div[data-testid="stAlert"] {
    border-radius: 12px;
}

[data-testid="stDataFrame"] {
    border: 1px solid #E7DDF1;
    border-radius: 12px;
}

.pro-card {
    background: white;
    border: 1px solid #E7DDF1;
    border-radius: 14px;
    padding: 18px;
    margin-bottom: 10px;
}

.small-muted {
    color: #746A82;
    font-size: 0.85rem;
}
</style>
""", unsafe_allow_html=True)

# =========================================================
# 3. DATABASE
# =========================================================

def get_connection():
    return sqlite3.connect(DB_NAME, check_same_thread=False)


def init_database():
    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                variant_name TEXT,
                gene TEXT,
                transcript TEXT,
                hgvs TEXT,
                classification TEXT,
                evidence_counts TEXT,
                selected_criteria TEXT,
                evidence_notes TEXT,
                matched_rules TEXT,
                reason TEXT
            )
        """)

        # Check existing database columns
        existing_columns = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(analyses)"
            ).fetchall()
        }

        # Add missing columns without deleting existing data
        required_columns = {
            "created_at": "TEXT",
            "variant_name": "TEXT",
            "gene": "TEXT",
            "transcript": "TEXT",
            "hgvs": "TEXT",
            "classification": "TEXT",
            "evidence_counts": "TEXT",
            "selected_criteria": "TEXT",
            "evidence_notes": "TEXT",
            "matched_rules": "TEXT",
            "reason": "TEXT"
        }

        for column, data_type in required_columns.items():
            if column not in existing_columns:
                conn.execute(
                    f"ALTER TABLE analyses ADD COLUMN {column} {data_type}"
                )

        conn.commit()


def save_record(record):
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO analyses (
                created_at, variant_name, gene, transcript, hgvs,
                classification, evidence_counts, selected_criteria,
                evidence_notes, matched_rules, reason
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            record.get("variant_name", ""),
            record.get("gene", ""),
            record.get("transcript", ""),
            record.get("hgvs", ""),
            record["classification"],
            json.dumps(record["counts"]),
            json.dumps(record["selected"]),
            json.dumps(record.get("notes", {})),
            json.dumps(record["matched"]),
            record["reason"]
        ))
        conn.commit()

def load_history():
    with get_connection() as conn:
        return pd.read_sql_query(
            "SELECT * FROM analyses ORDER BY id DESC", conn
        )

def delete_record(record_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM analyses WHERE id = ?", (record_id,))
        conn.commit()

init_database()

# =========================================================
# 4. CLASSIFICATION RULES
# =========================================================

PATHOGENIC_RULES = {
    "P1": lambda c: c["PVS"] >= 1 and c["PS"] >= 1,
    "P2": lambda c: c["PVS"] >= 1 and c["PM"] >= 2,
    "P3": lambda c: c["PVS"] >= 1 and c["PM"] >= 1 and c["PP"] >= 1,
    "P4": lambda c: c["PVS"] >= 1 and c["PP"] >= 2,
    "P5": lambda c: c["PS"] >= 2,
    "P6": lambda c: c["PS"] >= 1 and c["PM"] >= 3,
    "P7": lambda c: c["PS"] >= 1 and c["PM"] >= 2 and c["PP"] >= 2,
    "P8": lambda c: c["PS"] >= 1 and c["PM"] >= 1 and c["PP"] >= 4,
}

LIKELY_PATHOGENIC_RULES = {
    "LP1": lambda c: c["PVS"] >= 1 and c["PM"] >= 1,
    "LP2": lambda c: c["PS"] >= 1 and 1 <= c["PM"] <= 2,
    "LP3": lambda c: c["PS"] >= 1 and c["PP"] >= 2,
    "LP4": lambda c: c["PM"] >= 3,
    "LP5": lambda c: c["PM"] >= 2 and c["PP"] >= 2,
    "LP6": lambda c: c["PM"] >= 1 and c["PP"] >= 4,
}

BENIGN_RULES = {
    "B1": lambda c: c["BA"] >= 1,
    "B2": lambda c: c["BS"] >= 2,
}

LIKELY_BENIGN_RULES = {
    "LB1": lambda c: c["BS"] >= 1 and c["BP"] >= 1,
    "LB2": lambda c: c["BP"] >= 2,
}

def calculate_counts(selected):
    return {
        "PVS": int(selected.get("PVS1", False)),
        "PS": sum(bool(selected.get(x, False)) for x in
                  ["PS1", "PS2", "PS3", "PS4"]),
        "PM": sum(bool(selected.get(x, False)) for x in
                  ["PM1", "PM2", "PM3", "PM4", "PM5", "PM6"]),
        "PP": sum(bool(selected.get(x, False)) for x in
                  ["PP1", "PP2", "PP3", "PP4"]),
        "BA": int(bool(selected.get("BA1", False))),
        "BS": sum(bool(selected.get(x, False)) for x in
                  ["BS1", "BS2", "BS3", "BS4"]),
        "BP": sum(bool(selected.get(x, False)) for x in
                  ["BP1", "BP2", "BP3", "BP4", "BP5", "BP7"])
    }

def classify_variant(counts):
    matched = {
        "Pathogenic": [
            rule for rule, condition in PATHOGENIC_RULES.items()
            if condition(counts)
        ],
        "Likely Pathogenic": [
            rule for rule, condition in LIKELY_PATHOGENIC_RULES.items()
            if condition(counts)
        ],
        "Benign": [
            rule for rule, condition in BENIGN_RULES.items()
            if condition(counts)
        ],
        "Likely Benign": [
            rule for rule, condition in LIKELY_BENIGN_RULES.items()
            if condition(counts)
        ]
    }

    pathogenic_side = bool(
        matched["Pathogenic"] or matched["Likely Pathogenic"]
    )
    benign_side = bool(
        matched["Benign"] or matched["Likely Benign"]
    )

    # Application conflict policy:
    # a qualifying rule on both sides results in VUS.
    if pathogenic_side and benign_side:
        return (
            "VUS", matched,
            "Conflicting pathogenic-side and benign-side rules."
        )

    # Stronger classification wins within each side.
    if matched["Pathogenic"]:
        return "Pathogenic", matched, "Pathogenic rule(s) satisfied."

    if matched["Likely Pathogenic"]:
        return "Likely Pathogenic", matched, "Likely Pathogenic rule(s) satisfied."

    if matched["Benign"]:
        return "Benign", matched, "Benign rule(s) satisfied."

    if matched["Likely Benign"]:
        return "Likely Benign", matched, "Likely Benign rule(s) satisfied."

    return "VUS", matched, "No classification combination was satisfied."

def make_record(variant_name, gene, transcript, hgvs, selected, notes):
    counts = calculate_counts(selected)
    classification, matched, reason = classify_variant(counts)

    return {
        "variant_name": variant_name,
        "gene": gene,
        "transcript": transcript,
        "hgvs": hgvs,
        "selected": selected,
        "notes": notes,
        "counts": counts,
        "classification": classification,
        "matched": matched,
        "reason": reason
    }

# =========================================================
# 5. EXPORT FUNCTIONS
# =========================================================

def make_pdf(record):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=40,
        leftMargin=40,
        topMargin=40,
        bottomMargin=40
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PurpleTitle",
        parent=styles["Title"],
        textColor=colors.HexColor("#68419A"),
        fontSize=21
    )

    story = [
        Paragraph("ACMG Reader Pro", title_style),
        Paragraph("Variant Classification Report", styles["Heading2"]),
        Spacer(1, 14)
    ]

    details = [
        ["Variant", record.get("variant_name", "")],
        ["Gene", record.get("gene", "")],
        ["Transcript", record.get("transcript", "")],
        ["HGVS", record.get("hgvs", "")],
        ["Classification", record["classification"]],
        ["Reason", record["reason"]]
    ]

    table = Table(details, colWidths=[120, 360])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EFE7F7")),
        ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#29243A")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#DDD0EA")),
        ("PADDING", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP")
    ]))
    story.append(table)
    story.append(Spacer(1, 18))

    story.append(Paragraph("Evidence Group Counts", styles["Heading2"]))
    count_data = [["Group", "Count"]] + [
        [key, str(value)] for key, value in record["counts"].items()
    ]
    count_table = Table(count_data, colWidths=[180, 100])
    count_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#68419A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#DDD0EA")),
        ("PADDING", (0, 0), (-1, -1), 7)
    ]))
    story.append(count_table)
    story.append(Spacer(1, 18))

    story.append(Paragraph("Satisfied Rules", styles["Heading2"]))
    for category, rules in record["matched"].items():
        rule_text = ", ".join(rules) if rules else "None"
        story.append(Paragraph(
            f"<b>{category}:</b> {rule_text}", styles["BodyText"]
        ))
        story.append(Spacer(1, 5))

    story.append(Spacer(1, 18))
    story.append(Paragraph("Evidence Notes", styles["Heading2"]))
    for criterion, note in record.get("notes", {}).items():
        if note:
            story.append(Paragraph(
                f"<b>{criterion}:</b> {note}", styles["BodyText"]
            ))
            story.append(Spacer(1, 4))

    story.append(Spacer(1, 20))
    story.append(Paragraph(
        "Educational research prototype based on the ACMG/AMP 2015 "
        "combination framework. Not intended for clinical diagnosis. "
        "Gene-specific and disease-specific specifications may modify "
        "criterion strength and interpretation.",
        styles["Italic"]
    ))

    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()

def make_excel(dataframe):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        dataframe.to_excel(writer, index=False, sheet_name="Analyses")
    buffer.seek(0)
    return buffer.getvalue()

# =========================================================
# 6. BATCH ANALYSIS
# =========================================================

def truthy(value):
    if pd.isna(value):
        return False
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {
        "1", "true", "yes", "y", "selected"
    }

def process_batch(dataframe):
    results = []

    for _, row in dataframe.iterrows():
        selected = {
            criterion: truthy(row.get(criterion, False))
            for criterion in ALL_CRITERIA
        }

        counts = calculate_counts(selected)
        classification, matched, reason = classify_variant(counts)

        results.append({
            "variant_name": row.get("variant_name", row.get("Variant", "Unnamed")),
            "gene": row.get("gene", row.get("Gene", "")),
            "hgvs": row.get("hgvs", row.get("HGVS", "")),
            "classification": classification,
            **counts,
            "matched_rules": json.dumps(matched),
            "reason": reason
        })

    return pd.DataFrame(results)

# =========================================================
# 7. SIDEBAR NAVIGATION
# =========================================================

with st.sidebar:
    st.markdown("# 🧬 ACMG")
    st.markdown("### READER PRO")
    st.caption("GENOMIC INTERPRETATION PLATFORM")
    st.divider()

    page = st.radio(
        "Navigation",
        [
            "Dashboard",
            "New Analysis",
            "Batch Analysis",
            "Reports & Export",
            "History"
        ],
        label_visibility="collapsed"
    )

    st.divider()
    st.caption("Framework: ACMG/AMP 2015")
    st.caption("Educational research prototype")

history = load_history()

# =========================================================
# 8. DASHBOARD
# =========================================================

if page == "Dashboard":
    st.title("Dashboard")
    st.caption("Overview of your variant interpretation workspace.")

    total = len(history)

    classifications = [
        "Pathogenic", "Likely Pathogenic", "VUS",
        "Likely Benign", "Benign"
    ]

    counts_by_class = {
        name: int((history["classification"] == name).sum())
        if total else 0
        for name in classifications
    }

    c1, c2, c3 = st.columns(3)
    c1.metric("Total Analyses", total)
    c2.metric("Pathogenic", counts_by_class["Pathogenic"])
    c3.metric("VUS", counts_by_class["VUS"])

    st.subheader("Classification Distribution")

    if total:
        chart_data = pd.DataFrame({
            "Classification": classifications,
            "Variants": [counts_by_class[x] for x in classifications]
        }).set_index("Classification")

        st.bar_chart(chart_data)
        st.subheader("Recent Analyses")
        st.dataframe(
            history[[
                "created_at", "variant_name", "gene", "classification"
            ]].head(10),
            use_container_width=True,
            hide_index=True
        )
    else:
        st.info("No analyses yet. Start by creating a new variant analysis.")

    st.subheader("Workspace")
    a, b, c = st.columns(3)
    a.markdown("**Evidence-based**")
    a.caption("Record criteria and supporting notes.")
    b.markdown("**Batch-ready**")
    b.caption("Analyze multiple variants from spreadsheets.")
    c.markdown("**Exportable**")
    c.caption("Generate reports and download results.")

# =========================================================
# 9. NEW ANALYSIS
# =========================================================

elif page == "New Analysis":
    st.title("New Variant Analysis")
    st.caption("Enter variant information and select applicable evidence.")

    col1, col2 = st.columns(2)
    with col1:
        variant_name = st.text_input("Variant name / ID")
        gene = st.text_input("Gene symbol")
    with col2:
        transcript = st.text_input("Transcript")
        hgvs = st.text_input("HGVS notation")

    st.divider()
    st.subheader("Evidence Criteria")

    selected = {}

    for group_name, criteria in CRITERIA_GROUPS.items():
        with st.expander(group_name, expanded=True):
            cols = st.columns(4)
            for index, criterion in enumerate(criteria):
                with cols[index % 4]:
                    selected[criterion] = st.checkbox(
                        criterion,
                        key=f"new_{criterion}"
                    )

    chosen = [key for key, value in selected.items() if value]

    notes = {}
    if chosen:
        st.subheader("Evidence Documentation")
        st.caption("Add an explanation or source for each selected criterion.")

        for criterion in chosen:
            with st.expander(f"Document {criterion}"):
                notes[criterion] = st.text_area(
                    f"Explanation / evidence source for {criterion}",
                    key=f"note_{criterion}",
                    height=90
                )

    if st.button("Classify Variant", use_container_width=True):
        record = make_record(
            variant_name, gene, transcript, hgvs, selected, notes
        )
        st.session_state["current_record"] = record
        st.session_state["saved_current"] = False

    if "current_record" in st.session_state:
        record = st.session_state["current_record"]

        st.divider()
        st.subheader("Classification Result")

        colors_by_class = {
            "Pathogenic": "🔴",
            "Likely Pathogenic": "🟠",
            "VUS": "🟣",
            "Likely Benign": "🟡",
            "Benign": "🟢"
        }

        st.markdown(
            f"## {colors_by_class[record['classification']]} "
            f"{record['classification']}"
        )
        st.write(record["reason"])

        if (
            record["matched"]["Pathogenic"]
            or record["matched"]["Likely Pathogenic"]
        ) and (
            record["matched"]["Benign"]
            or record["matched"]["Likely Benign"]
        ):
            st.warning(
                "Conflict warning: qualifying rules from both sides "
                "are present. The application returns VUS under the "
                "selected conflict policy. Expert review is required."
            )

        metric_cols = st.columns(7)
        for col, (group, value) in zip(
            metric_cols, record["counts"].items()
        ):
            col.metric(group, value)

        st.subheader("Matched Rules")
        for category, rules in record["matched"].items():
            st.write(
                f"**{category}:** {', '.join(rules) if rules else 'None'}"
            )

        if st.button("Save Analysis to History"):
            if not st.session_state.get("saved_current", False):
                save_record(record)
                st.session_state["saved_current"] = True
                st.success("Analysis saved.")
            else:
                st.info("This analysis has already been saved.")

        st.download_button(
            "Download PDF Report",
            data=make_pdf(record),
            file_name="ACMG_variant_report.pdf",
            mime="application/pdf",
            use_container_width=True
        )

# =========================================================
# 10. BATCH ANALYSIS
# =========================================================

elif page == "Batch Analysis":
    st.title("Batch Analysis")
    st.caption("Upload a CSV or Excel file containing multiple variants.")

    st.info(
        "Use one row per variant. Include a variant_name column and "
        "criterion columns such as PVS1, PS1, PM1, PP1, BA1, BS1 and BP1. "
        "Use 1/0, True/False or Yes/No values."
    )

    template = pd.DataFrame(columns=[
        "variant_name", "gene", "hgvs", *ALL_CRITERIA
    ])

    st.download_button(
        "Download Input Template",
        data=template.to_csv(index=False).encode("utf-8"),
        file_name="ACMG_batch_template.csv",
        mime="text/csv"
    )

    uploaded = st.file_uploader(
        "Upload CSV or Excel file",
        type=["csv", "xlsx"]
    )

    if uploaded:
        try:
            if uploaded.name.lower().endswith(".csv"):
                batch_input = pd.read_csv(uploaded)
            else:
                batch_input = pd.read_excel(uploaded)

            st.subheader("Input Preview")
            st.dataframe(batch_input.head(20), use_container_width=True)

            missing = [
                criterion for criterion in ALL_CRITERIA
                if criterion not in batch_input.columns
            ]

            if missing:
                st.caption(
                    "Criteria columns not supplied will be treated as "
                    "not selected: " + ", ".join(missing)
                )

            if st.button("Run Batch Classification"):
                results = process_batch(batch_input)
                st.session_state["batch_results"] = results
                st.success(
                    f"Processed {len(results)} variants."
                )

        except Exception as error:
            st.error(f"Could not read the file: {error}")

    if "batch_results" in st.session_state:
        results = st.session_state["batch_results"]

        st.subheader("Batch Results")
        st.dataframe(results, use_container_width=True, hide_index=True)

        st.download_button(
            "Download Batch Results (CSV)",
            data=results.to_csv(index=False).encode("utf-8"),
            file_name="ACMG_batch_results.csv",
            mime="text/csv"
        )

        st.download_button(
            "Download Batch Results (Excel)",
            data=make_excel(results),
            file_name="ACMG_batch_results.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

        if st.button("Save All Batch Results to History"):
            for _, row in results.iterrows():
                selected = {
                    criterion: False for criterion in ALL_CRITERIA
                }
                counts = {
                    key: int(row[key])
                    for key in ["PVS", "PS", "PM", "PP", "BA", "BS", "BP"]
                }
                matched = json.loads(row["matched_rules"])

                record = {
                    "variant_name": str(row["variant_name"]),
                    "gene": str(row["gene"]),
                    "transcript": "",
                    "hgvs": str(row["hgvs"]),
                    "classification": row["classification"],
                    "counts": counts,
                    "selected": selected,
                    "notes": {},
                    "matched": matched,
                    "reason": row["reason"]
                }
                save_record(record)

            st.success("Batch results saved to history.")

# =========================================================
# 11. REPORTS & EXPORT
# =========================================================

elif page == "Reports & Export":
    st.title("Reports & Export")
    st.caption("Download saved analysis records.")

    history = load_history()

    if history.empty:
        st.info("No saved analyses available.")
    else:
        st.metric("Saved Analyses", len(history))

        st.download_button(
            "Export All Records (CSV)",
            data=history.to_csv(index=False).encode("utf-8"),
            file_name="ACMG_history.csv",
            mime="text/csv"
        )

        st.download_button(
            "Export All Records (Excel)",
            data=make_excel(history),
            file_name="ACMG_history.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

        st.dataframe(
            history[[
                "id", "created_at", "variant_name", "gene",
                "hgvs", "classification"
            ]],
            use_container_width=True,
            hide_index=True
        )

        selected_id = st.selectbox(
            "Choose a saved record for PDF export",
            history["id"].tolist()
        )

        selected_row = history[history["id"] == selected_id].iloc[0]

        pdf_record = {
            "variant_name": selected_row["variant_name"],
            "gene": selected_row["gene"],
            "transcript": selected_row["transcript"],
            "hgvs": selected_row["hgvs"],
            "classification": selected_row["classification"],
            "counts": json.loads(selected_row["evidence_counts"]),
            "selected": json.loads(selected_row["selected_criteria"]),
            "notes": json.loads(selected_row["evidence_notes"]),
            "matched": json.loads(selected_row["matched_rules"]),
            "reason": selected_row["reason"]
        }

        st.download_button(
            "Download Selected PDF Report",
            data=make_pdf(pdf_record),
            file_name=f"ACMG_record_{selected_id}.pdf",
            mime="application/pdf"
        )

# =========================================================
# 12. HISTORY
# =========================================================

elif page == "History":
    st.title("Analysis History")
    st.caption("Search, filter and review previous variant assessments.")

    history = load_history()

    if history.empty:
        st.info("No saved analyses yet.")
    else:
        search = st.text_input(
            "Search by variant, gene or HGVS"
        )

        classification_filter = st.selectbox(
            "Filter by classification",
            [
                "All",
                "Pathogenic",
                "Likely Pathogenic",
                "VUS",
                "Likely Benign",
                "Benign"
            ]
        )

        filtered = history.copy()

        if search:
            mask = (
                filtered["variant_name"].fillna("").str.contains(
                    search, case=False
                )
                | filtered["gene"].fillna("").str.contains(
                    search, case=False
                )
                | filtered["hgvs"].fillna("").str.contains(
                    search, case=False
                )
            )
            filtered = filtered[mask]

        if classification_filter != "All":
            filtered = filtered[
                filtered["classification"] == classification_filter
            ]

        st.write(f"Records found: {len(filtered)}")

        st.dataframe(
            filtered[[
                "id", "created_at", "variant_name",
                "gene", "hgvs", "classification"
            ]],
            use_container_width=True,
            hide_index=True
        )

        if not filtered.empty:
            record_id = st.selectbox(
                "Select record ID",
                filtered["id"].tolist()
            )

            row = filtered[filtered["id"] == record_id].iloc[0]

            with st.expander("View selected record details"):
                st.write("Variant:", row["variant_name"])
                st.write("Gene:", row["gene"])
                st.write("HGVS:", row["hgvs"])
                st.write("Classification:", row["classification"])
                st.write("Evidence counts:", json.loads(row["evidence_counts"]))
                st.write("Selected criteria:", json.loads(row["selected_criteria"]))
                st.write("Evidence notes:", json.loads(row["evidence_notes"]))
                st.write("Matched rules:", json.loads(row["matched_rules"]))
                st.write("Reason:", row["reason"])

            if st.button("Delete Selected Record"):
                delete_record(int(record_id))
                st.success("Record deleted.")
                st.rerun()

# =========================================================
# 13. FOOTER
# =========================================================

st.divider()
st.caption(
    "ACMG Reader Pro | Educational research prototype | "
    "ACMG/AMP 2015 combination framework"
)
st.caption(
    "This software does not replace expert variant interpretation. "
    "Use gene-specific and disease-specific specifications where available."
)
