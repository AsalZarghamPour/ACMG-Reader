
import streamlit as st
import sqlite3
import json
from datetime import datetime

# -----------------------------
# APP CONFIGURATION
# -----------------------------
st.set_page_config(
    page_title="ACMG Reader",
    page_icon="🧬",
    layout="wide"
)

st.markdown("""
<style>
.stApp {
    background-color: #faf8ff;
}
h1, h2, h3 {
    color: #54258a;
}
div.stButton > button {
    background-color: #7138a8;
    color: white;
    border-radius: 10px;
    border: none;
}
</style>
""", unsafe_allow_html=True)

st.title("🧬 ACMG Reader")
st.caption("ACMG/AMP Evidence Classification Tool")
st.info(
    "Educational research prototype based on the 2015 ACMG/AMP "
    "combination framework. Not intended for clinical diagnosis."
)

# -----------------------------
# DATABASE
# -----------------------------
DB_NAME = "acmg_history.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT,
            variant_name TEXT,
            classification TEXT,
            evidence_counts TEXT,
            matched_rules TEXT
        )
    """)
    conn.commit()
    conn.close()

def save_analysis(name, classification, counts, matched_rules):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO analyses
        (created_at, variant_name, classification,
         evidence_counts, matched_rules)
        VALUES (?, ?, ?, ?, ?)
    """, (
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        name,
        classification,
        json.dumps(counts),
        json.dumps(matched_rules)
    ))
    conn.commit()
    conn.close()

def get_history():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, created_at, variant_name, classification,
               evidence_counts, matched_rules
        FROM analyses
        ORDER BY id DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return rows

init_db()

# -----------------------------
# EVIDENCE CRITERIA
# -----------------------------
CRITERIA = {
    "Very Strong Pathogenic": ["PVS1"],
    "Strong Pathogenic": ["PS1", "PS2", "PS3", "PS4"],
    "Moderate Pathogenic": [
        "PM1", "PM2", "PM3", "PM4", "PM5", "PM6"
    ],
    "Supporting Pathogenic": [
        "PP1", "PP2", "PP3", "PP4"
    ],
    "Stand-alone Benign": ["BA1"],
    "Strong Benign": ["BS1", "BS2", "BS3", "BS4"],
    "Supporting Benign": [
        "BP1", "BP2", "BP3", "BP4", "BP5", "BP7"
    ]
}

# -----------------------------
# RULE DEFINITIONS
# -----------------------------
PATHOGENIC_RULES = {
    "P1": lambda c: c["PVS"] >= 1 and c["PS"] >= 1,
    "P2": lambda c: c["PVS"] >= 1 and c["PM"] >= 2,
    "P3": lambda c: c["PVS"] >= 1 and c["PM"] >= 1 and c["PP"] >= 1,
    "P4": lambda c: c["PVS"] >= 1 and c["PP"] >= 2,
    "P5": lambda c: c["PS"] >= 2,
    "P6": lambda c: c["PS"] >= 1 and c["PM"] >= 3,
    "P7": lambda c: c["PM"] >= 2 and c["PP"] >= 2,
    "P8": lambda c: c["PM"] >= 1 and c["PP"] >= 4,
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

# -----------------------------
# CLASSIFICATION ENGINE
# -----------------------------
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

    # Conflict: at least one classification rule on each side
    if pathogenic_side and benign_side:
        classification = "VUS"
        reason = "Conflicting pathogenic and benign classification rules."

    # Stronger classification wins within each side
    elif matched["Pathogenic"]:
        classification = "Pathogenic"
        reason = "At least one Pathogenic rule was satisfied."

    elif matched["Likely Pathogenic"]:
        classification = "Likely Pathogenic"
        reason = "At least one Likely Pathogenic rule was satisfied."

    elif matched["Benign"]:
        classification = "Benign"
        reason = "At least one Benign rule was satisfied."

    elif matched["Likely Benign"]:
        classification = "Likely Benign"
        reason = "At least one Likely Benign rule was satisfied."

    else:
        classification = "VUS"
        reason = "No classification rule was satisfied."

    return classification, matched, reason

# -----------------------------
# INPUT INTERFACE
# -----------------------------
st.header("Variant Information")

variant_name = st.text_input(
    "Variant name / ID",
    placeholder="Example: BRCA1 c.5266dupC"
)

st.header("Evidence Selection")
st.write("Select all evidence criteria applicable to this variant.")

selected = {}

for group_name, criteria_list in CRITERIA.items():
    with st.expander(group_name, expanded=True):
        cols = st.columns(4)

        for i, criterion in enumerate(criteria_list):
            with cols[i % 4]:
                selected[criterion] = st.checkbox(
                    criterion,
                    key=f"criterion_{criterion}"
                )

st.caption(
    "PP5 and BP6 are excluded from automated calculations "
    "because they are not recommended for use by ClinGen."
)

# -----------------------------
# COUNT EVIDENCE
# -----------------------------
counts = {
    "PVS": sum(selected.get(x, False) for x in ["PVS1"]),
    "PS": sum(selected.get(x, False) for x in ["PS1", "PS2", "PS3", "PS4"]),
    "PM": sum(selected.get(x, False) for x in [
        "PM1", "PM2", "PM3", "PM4", "PM5", "PM6"
    ]),
    "PP": sum(selected.get(x, False) for x in [
        "PP1", "PP2", "PP3", "PP4"
    ]),
    "BA": sum(selected.get(x, False) for x in ["BA1"]),
    "BS": sum(selected.get(x, False) for x in [
        "BS1", "BS2", "BS3", "BS4"
    ]),
    "BP": sum(selected.get(x, False) for x in [
        "BP1", "BP2", "BP3", "BP4", "BP5", "BP7"
    ])
}

# -----------------------------
# CALCULATE
# -----------------------------
if st.button("Classify Variant", use_container_width=True):

    classification, matched, reason = classify_variant(counts)

    st.session_state["result"] = {
        "classification": classification,
        "matched": matched,
        "reason": reason,
        "counts": counts
    }

if "result" in st.session_state:

    result = st.session_state["result"]
    classification = result["classification"]
    matched = result["matched"]

    st.divider()
    st.header("Classification Result")

    colors = {
        "Pathogenic": "🔴",
        "Likely Pathogenic": "🟠",
        "VUS": "🟣",
        "Likely Benign": "🟡",
        "Benign": "🟢"
    }

    st.subheader(
        f"{colors[classification]} {classification}"
    )

    st.write(result["reason"])

    if classification == "VUS" and (
        matched["Pathogenic"] or matched["Likely Pathogenic"]
    ) and (
        matched["Benign"] or matched["Likely Benign"]
    ):
        st.warning(
            "Conflict warning: pathogenic-side and benign-side "
            "classification rules are both satisfied. "
            "Manual review is required."
        )

    st.subheader("Evidence Group Counts")

    cols = st.columns(7)
    for col, (group, value) in zip(cols, counts.items()):
        col.metric(group, value)

    st.subheader("Satisfied Rules")

    for category, rules in matched.items():
        with st.expander(f"{category} ({len(rules)} rules)"):
            if rules:
                for rule in rules:
                    st.write(f"✓ {rule}")
            else:
                st.write("No rules satisfied.")

    st.subheader("Save Analysis")

    if st.button("Save to Database"):
        save_analysis(
            variant_name or "Unnamed variant",
            classification,
            counts,
            matched
        )
        st.success("Analysis saved successfully.")

# -----------------------------
# HISTORY / DATABASE
# -----------------------------
st.divider()
st.header("Analysis Database")

history = get_history()

if history:
    for row in history:
        record_id, date, name, classification, evidence, rules = row

        with st.expander(
            f"{name} | {classification} | {date}"
        ):
            st.write("Record ID:", record_id)
            st.write("Evidence counts:", json.loads(evidence))
            st.write("Matched rules:", json.loads(rules))
else:
    st.info("No saved analyses yet.")

st.caption(
    "ACMG Reader | Educational research prototype | "
    "Always review gene-specific and disease-specific criteria."
)
