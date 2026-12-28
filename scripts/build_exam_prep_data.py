"""
Regenerate data/exam-prep.json and the 'examPrep' section of data/summary.json
from the Exam Prep Karo District Report workbook, matched against the ECO
Club secondary school master list. Every Secondary school
(Government/Aided/Private) is included, whether or not it has registered on
the Exam Prep Karo portal, so the report can show both Registered and
Pending schools (like Notification/Plantation/Quiz/E-Waste).

Usage:
    python build_exam_prep_data.py <path-to-master-data-folder> <path-to-exam-prep-xlsx>

The master-data folder must contain:
    Secondary School List .xlsx   (sheets: Govt Schools, Aided Schools , UP Board Private School)
The exam-prep file must be the Exam_Prep_Karo_District_Report.xlsx export
(sheet: Registered, columns: UDISE (11-Digit), Learners Linked, ...).
"""
import pandas as pd
import json, re, os, sys

if len(sys.argv) < 3:
    print(__doc__)
    sys.exit(1)

BASE = sys.argv[1]
EXAM_PREP_PATH = sys.argv[2]
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')
os.makedirs(OUT, exist_ok=True)

def norm_udise(v):
    return str(v).strip().split('.')[0].lstrip('0')

MADARSA_RE = re.compile(r'\b(?:MADARSA|MADARASA|MADARSHA|MADRASA|MADRSA|MADRSHA)\b')

DISTRICT_MAP = {
    'AMBED. NAGAR': 'AMBEDKAR NAGAR', 'AMETHI - CSM NAGAR': 'AMETHI',
    'BULAND.': 'BULANDSHAHR', 'FAIZABAD': 'AYODHYA',
    'G B NAGAR': 'GAUTAM BUDDHA NAGAR', 'HAMIRPUR (U.P.)': 'HAMIRPUR',
    'HAPUR (PANCHSHEEL NAGAR)': 'HAPUR', 'JYOTIBA PHULE NAGAR (AMROHA)': 'AMROHA',
    'KANP. DEHAT': 'KANPUR DEHAT', 'KANP. NAGAR': 'KANPUR NAGAR',
    'KANSHIRAM NAGAR': 'KASGANJ', 'RAE BARELI': 'RAEBARELI',
    'SAMBHAL (BHIM NAGAR)': 'SAMBHAL', 'SANT KABIR NAG.': 'SANT KABIR NAGAR',
    'SHAMLI (PRABUDH NAGAR)': 'SHAMLI', 'BARABANKI': 'BARA BANKI',
    'BHADOI': 'BHADOHI', 'MAHARAJGANJ': 'MAHRAJGANJ', 'SHRAWASTI': 'SHRAVASTI',
}
def norm_dist(v):
    n = str(v).strip().upper()
    return DISTRICT_MAP.get(n, n)

print("Loading Exam Prep Karo data...")
reg = pd.read_excel(EXAM_PREP_PATH, sheet_name='Registered')
reg['U'] = reg['UDISE (11-Digit)'].apply(norm_udise)

print("Loading school master...")
govt  = pd.read_excel(os.path.join(BASE, 'Secondary School List .xlsx'), sheet_name='Govt Schools')
aided = pd.read_excel(os.path.join(BASE, 'Secondary School List .xlsx'), sheet_name='Aided Schools ')
priv  = pd.read_excel(os.path.join(BASE, 'Secondary School List .xlsx'), sheet_name='UP Board Private School')
priv = priv.rename(columns={c: c.strip() for c in priv.columns})

def build_pool(govt, aided, priv):
    pg = govt[['District Name', 'School Name', 'UDISE Code']].copy()
    pg['District'] = pg['District Name'].apply(norm_dist)
    pg['UDISE_norm'] = pg['UDISE Code'].apply(norm_udise)
    pg['Category'] = 'G'

    pa = aided[['District Name', 'School Name', 'UDISE Code']].copy()
    pa['District'] = pa['District Name'].apply(norm_dist)
    pa['UDISE_norm'] = pa['UDISE Code'].apply(norm_udise)
    pa['Category'] = 'A'

    pp = priv[['District Name', 'School Name', 'Udise Code']].copy()
    pp['District'] = pp['District Name'].apply(norm_dist)
    pp['UDISE_norm'] = pp['Udise Code'].apply(norm_udise)
    pp['Category'] = 'P'

    pool = pd.concat([
        pg[['District', 'School Name', 'UDISE_norm', 'Category']],
        pa[['District', 'School Name', 'UDISE_norm', 'Category']],
        pp[['District', 'School Name', 'UDISE_norm', 'Category']],
    ], ignore_index=True)
    pool['School Name'] = pool['School Name'].astype(str).str.strip()
    pool = pool.drop_duplicates(subset='UDISE_norm', keep='first')
    madarsa_mask = pool['School Name'].str.upper().str.contains(MADARSA_RE)
    pool = pool[~madarsa_mask].reset_index(drop=True)
    return pool

pool = build_pool(govt, aided, priv)
print(f"Secondary school pool (Govt+Aided+Private, madarsa excluded): {len(pool):,}")

reg_by_udise = reg.drop_duplicates(subset='U', keep='first').set_index('U')
learners_by_udise = reg_by_udise['Learners Linked'].to_dict()

pool['learners'] = pool['UDISE_norm'].map(learners_by_udise).fillna(0).astype(int)
pool['s'] = pool['UDISE_norm'].isin(set(reg['U'])).astype(int)

exam_prep_records = [{
    'd': r.District, 'c': r.Category, 'n': r._1, 'u': r.UDISE_norm,
    's': int(r.s), 'learners': int(r.learners),
} for r in pool.itertuples(index=False)]

with open(os.path.join(OUT, 'exam-prep.json'), 'w', encoding='utf-8') as f:
    json.dump(exam_prep_records, f, ensure_ascii=False, separators=(',', ':'))
print(f"exam-prep.json: {len(exam_prep_records):,} secondary school records")

registered = pool[pool['s'] == 1]
exam_prep_summary = {
    'totalSchools': int(len(pool)),
    'registeredSchools': int(len(registered)),
    'pendingSchools': int(len(pool) - len(registered)),
    'totalLearnersLinked': int(registered['learners'].sum()),
    'schoolsWithLearners': int((registered['learners'] > 0).sum()),
    'govtSchools': int((registered['Category'] == 'G').sum()),
    'aidedSchools': int((registered['Category'] == 'A').sum()),
    'privSchools': int((registered['Category'] == 'P').sum()),
}

summary_path = os.path.join(OUT, 'summary.json')
with open(summary_path, encoding='utf-8') as f:
    summary = json.load(f)
summary['examPrep'] = exam_prep_summary
with open(summary_path, 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, separators=(',', ':'))
print("summary.json updated with 'examPrep' section")
print(exam_prep_summary)
