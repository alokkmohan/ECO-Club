"""
Regenerate data/exam-prep.json and the 'examPrep' section of data/summary.json
from the Exam Prep Karo console export, matched by UDISE against the
Government/Aided/Private secondary school master list. Onboarded schools that
are not in the master list (KV, JNV, others) are kept as their own categories,
so the totals agree with the console.

Usage:
    python build_exam_prep_data.py <master-data-folder> <exam-prep-folder>

The exam-prep folder must contain:
    *.csv                 newest one is used (School, UDISE, District, Type, Status, Learners linked)
    state_insights.json   learner figures shown only on the console's State insights page
"""
import pandas as pd
import glob, json, re, os, sys

if len(sys.argv) < 3:
    print(__doc__)
    sys.exit(1)

BASE = sys.argv[1]
EXAM_PREP_DIR = sys.argv[2]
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
csv_path = max(glob.glob(os.path.join(EXAM_PREP_DIR, '*.csv')), key=os.path.getmtime)
print(f"Export: {os.path.basename(csv_path)}")
reg = pd.read_csv(csv_path, dtype=str)
reg['U'] = reg['UDISE'].apply(norm_udise)
reg['learners'] = pd.to_numeric(reg['Learners linked'].str.replace(',', '')).fillna(0).astype(int)
reg = reg.drop_duplicates(subset='U', keep='first')
with open(os.path.join(EXAM_PREP_DIR, 'state_insights.json'), encoding='utf-8') as f:
    console = json.load(f)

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

master_total = len(pool)
pool['learners'] = pool['UDISE_norm'].map(reg.set_index('U')['learners']).fillna(0).astype(int)
pool['s'] = pool['UDISE_norm'].isin(set(reg['U'])).astype(int)

# Most rows in the export have no district, so take it from the UDISE district digits.
district_by_prefix = pool.groupby(pool['UDISE_norm'].str[:3])['District'].agg(lambda s: s.value_counts().index[0])
outside = reg[~reg['U'].isin(set(pool['UDISE_norm']))]
outside = pd.DataFrame({
    'District': outside['U'].str[:3].map(district_by_prefix),
    'School Name': outside['School'].str.strip(),
    'UDISE_norm': outside['U'],
    'Category': outside['Type'].isin(['KV', 'JNV']).map({True: 'K', False: 'O'}),
    'learners': outside['learners'],
    's': 1,
})
if outside['District'].isna().any():
    sys.exit(f"No district for UDISE: {outside.loc[outside['District'].isna(), 'UDISE_norm'].tolist()}")
schools = pd.concat([pool, outside], ignore_index=True)

records = [{
    'd': d, 'c': c, 'n': n, 'u': u, 's': int(s), 'learners': int(l),
} for d, c, n, u, s, l in schools[['District', 'Category', 'School Name', 'UDISE_norm', 's', 'learners']].itertuples(index=False)]
with open(os.path.join(OUT, 'exam-prep.json'), 'w', encoding='utf-8') as f:
    json.dump(records, f, ensure_ascii=False, separators=(',', ':'))
print(f"exam-prep.json: {len(records):,} records")

def counts(rows):
    on = rows[rows['s'] == 1]
    return {
        'onboarded': int(len(on)),
        'withLearners': int((on['learners'] > 0).sum()),
        'learners': int(on['learners'].sum()),
    }

def in_list(rows):
    return int(rows['Category'].isin(['G', 'A', 'P']).sum())

by_type = [{'key': k, 'inList': in_list(g), **counts(g)}
           for k in 'GAPKO' for g in [schools[schools['Category'] == k]]]
by_district = [{
    'district': d, 'inList': in_list(g), **counts(g),
    **{k: int(((g['Category'] == k) & (g['s'] == 1)).sum()) for k in 'GAPKO'},
} for d, g in schools.groupby('District')]

total = counts(schools)
exam_prep_summary = {
    'asOf': pd.Timestamp.fromtimestamp(os.path.getmtime(csv_path)).strftime('%d %b %Y, %I:%M %p'),
    'masterSchools': master_total,
    'masterOnboarded': int(pool['s'].sum()),
    **total,
    'noLearners': total['onboarded'] - total['withLearners'],
    'districtsOnboarded': sum(r['onboarded'] > 0 for r in by_district),
    'districts': len(by_district),
    'byType': by_type,
    'byDistrict': by_district,
    'console': console,
}
assert total['onboarded'] == len(reg) and total['learners'] == int(reg['learners'].sum())

summary_path = os.path.join(OUT, 'summary.json')
with open(summary_path, encoding='utf-8') as f:
    summary = json.load(f)
summary['examPrep'] = exam_prep_summary
with open(summary_path, 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, separators=(',', ':'))
print("summary.json updated with 'examPrep' section")
print({k: v for k, v in exam_prep_summary.items() if k not in ('byDistrict', 'console')})
