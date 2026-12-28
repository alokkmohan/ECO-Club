"""
Regenerate data/*.json from the ECO Club master workbook.

Usage:
    python build_site_data.py <path-to-master-data-folder>

The source folder must contain:
    Secondary School List .xlsx        (sheets: Govt Schools, Aided Schools , UP Board Private School)
    All_Schools_with_Notifications_UTTAR PRADESH.xlsx
    Eco_Clubs_plantation_Uttar_Pradesh_all_schools.xlsx  (sheet: Schools)
    block.xlsx                         (sheet: Enrolment Details - Class Wise , columns: District Name, Block Name, School Name, UDISE Code)
    Plantation target.csv              (columns: S.No, District, Target)
"""
import pandas as pd
import json, re, os, sys

if len(sys.argv) < 2:
    print(__doc__)
    sys.exit(1)

BASE = sys.argv[1]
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

def find_notification_file(base):
    exact = os.path.join(base, 'All_Schools_with_Notifications_UTTAR PRADESH.xlsx')
    candidates = [
        os.path.join(base, f) for f in os.listdir(base)
        if f.lower().endswith('.xlsx') and 'notif' in f.lower()
        and not f.upper().startswith('ECO_CLUB')
    ]
    if not candidates:
        return exact
    return max(candidates, key=os.path.getmtime)

print("Loading source data...")
notif_path = find_notification_file(BASE)
print(f"Notification file: {os.path.basename(notif_path)}")
notif = pd.read_excel(notif_path)
plant = pd.read_excel(os.path.join(BASE, 'Eco_Clubs_plantation_Uttar_Pradesh_all_schools.xlsx'), sheet_name='Schools')
govt  = pd.read_excel(os.path.join(BASE, 'Secondary School List .xlsx'), sheet_name='Govt Schools')
aided = pd.read_excel(os.path.join(BASE, 'Secondary School List .xlsx'), sheet_name='Aided Schools ')
priv  = pd.read_excel(os.path.join(BASE, 'Secondary School List .xlsx'), sheet_name='UP Board Private School')
block = pd.read_excel(os.path.join(BASE, 'block.xlsx'), sheet_name='Enrolment Details - Class Wise ')
target = pd.read_csv(os.path.join(BASE, 'Plantation target.csv'))
target.columns = [c.strip() for c in target.columns]

TARGET_DISTRICT_MAP = {
    'BARABANKI': 'BARA BANKI',
    'LAKHIMPUR KHERI': 'KHERI',
    'MAHARAJGANJ': 'MAHRAJGANJ',
}
target['District'] = target['District'].astype(str).str.strip().str.upper()
target['District'] = target['District'].apply(lambda d: TARGET_DISTRICT_MAP.get(d, d))
target_by_district = target.set_index('District')['Target'].to_dict()

notif['U'] = notif['UDISE ID'].apply(norm_udise)
uploaded_udise = set(notif['U'])

plant['U'] = plant['UDISE'].apply(norm_udise)
done_udise = set(plant['U'])
trees_by_udise = plant.groupby('U')['Trees Planted'].sum().to_dict()
students_by_udise = plant.groupby('U')['Students'].sum().to_dict()
teachers_by_udise = plant.groupby('U')['Teachers'].sum().to_dict()
participants_by_udise = plant.groupby('U')['Total Participants'].sum().to_dict()

block['U'] = block['UDISE Code'].apply(norm_udise)
block_by_udise = block.drop_duplicates(subset='U', keep='first').set_index('U')['Block Name']

def build_pool(govt, aided, priv):
    pg = govt[['District Name', 'School Name', 'UDISE Code']].copy()
    pg['District'] = pg['District Name'].apply(norm_dist)
    pg['UDISE_norm'] = pg['UDISE Code'].apply(norm_udise)
    pg['Category'] = 'G'

    pa = aided[['District Name', 'School Name', 'UDISE Code']].copy()
    pa['District'] = pa['District Name'].apply(norm_dist)
    pa['UDISE_norm'] = pa['UDISE Code'].apply(norm_udise)
    pa['Category'] = 'A'

    priv2 = priv.rename(columns={c: c.strip() for c in priv.columns})
    pp = priv2[['District Name', 'School Name', 'Udise Code']].copy()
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
    pool['Block'] = pool['UDISE_norm'].map(block_by_udise).fillna('')
    return pool

full_pool = build_pool(govt, aided, priv)
print(f"Full pool (Govt+Aided+Private, madarsa excluded): {len(full_pool):,}")

# Districts whose private data was pulled from the state master list rather
# than an official district submission
priv2 = priv.rename(columns={c: c.strip() for c in priv.columns})
if 'Source' in priv2.columns:
    raw_source_udise = set(priv2.loc[priv2['Source'] == 'State Master List', 'Udise Code'].apply(norm_udise))
else:
    raw_source_udise = set()

notif_pool = full_pool.copy()
notif_pool['status'] = notif_pool['UDISE_norm'].isin(uploaded_udise).astype(int)

notif_records = [{
    'd': r.District, 'b': r.Block, 'c': r.Category,
    'n': r._1, 'u': r.UDISE_norm, 's': r.status,
} for r in notif_pool.itertuples(index=False)]

with open(os.path.join(OUT, 'notification.json'), 'w', encoding='utf-8') as f:
    json.dump(notif_records, f, ensure_ascii=False, separators=(',', ':'))
print(f"notification.json: {len(notif_records):,} records")

plant_pool = full_pool[full_pool['Category'].isin(['G', 'A', 'P'])].copy()
plant_pool['status'] = plant_pool['UDISE_norm'].isin(done_udise).astype(int)
plant_pool['trees'] = plant_pool['UDISE_norm'].map(trees_by_udise).fillna(0).astype(int)
plant_pool['students'] = plant_pool['UDISE_norm'].map(students_by_udise).fillna(0).astype(int)
plant_pool['teachers'] = plant_pool['UDISE_norm'].map(teachers_by_udise).fillna(0).astype(int)
plant_pool['participants'] = plant_pool['UDISE_norm'].map(participants_by_udise).fillna(0).astype(int)

plant_records = [{
    'd': r.District, 'b': r.Block, 'c': r.Category,
    'n': r._1, 'u': r.UDISE_norm, 's': r.status, 't': r.trees,
    'st': r.students, 'tc': r.teachers, 'pt': r.participants,
} for r in plant_pool.itertuples(index=False)]

with open(os.path.join(OUT, 'plantation.json'), 'w', encoding='utf-8') as f:
    json.dump(plant_records, f, ensure_ascii=False, separators=(',', ':'))
print(f"plantation.json: {len(plant_records):,} records")

def agg_district(pool, is_plant):
    rows = []
    for dist, grp in pool.groupby('District'):
        is_g = grp['Category'].eq('G')
        is_a = grp['Category'].eq('A')
        is_p = grp['Category'].eq('P')
        s = grp['status']
        row = {
            'district': dist,
            'govtTotal': int(is_g.sum()), 'govtDone': int((is_g & (s == 1)).sum()),
            'aidedTotal': int(is_a.sum()), 'aidedDone': int((is_a & (s == 1)).sum()),
        }
        if not is_plant:
            row['privTotal'] = int(is_p.sum())
            row['privDone'] = int((is_p & (s == 1)).sum())
            row['privRawSource'] = bool(grp.loc[is_p, 'UDISE_norm'].isin(raw_source_udise).any())
        else:
            row['privTotal'] = int(is_p.sum())
            row['privDone'] = int((is_p & (s == 1)).sum())
            row['govtTrees'] = int(grp.loc[is_g, 'trees'].sum())
            row['aidedTrees'] = int(grp.loc[is_a, 'trees'].sum())
            row['privTrees'] = int(grp.loc[is_p, 'trees'].sum())
            row['treesPlanted'] = int(grp['trees'].sum())
            row['students'] = int(grp['students'].sum())
            row['teachers'] = int(grp['teachers'].sum())
            row['participants'] = int(grp['participants'].sum())
            tgt = target_by_district.get(dist)
            row['target'] = int(tgt) if tgt is not None else None
            row['achievedPct'] = round(row['treesPlanted'] / tgt * 100, 1) if tgt else None
        rows.append(row)
    return sorted(rows, key=lambda r: r['district'])

summary = {
    'generated': pd.Timestamp.now().strftime('%d %b %Y, %I:%M %p'),
    'notification': {
        'totalSchools': len(notif_pool),
        'uploaded': int(notif_pool['status'].sum()),
        'pending': int((notif_pool['status'] == 0).sum()),
        'govtTotal': int(notif_pool['Category'].eq('G').sum()),
        'govtDone': int((notif_pool['Category'].eq('G') & (notif_pool['status']==1)).sum()),
        'aidedTotal': int(notif_pool['Category'].eq('A').sum()),
        'aidedDone': int((notif_pool['Category'].eq('A') & (notif_pool['status']==1)).sum()),
        'privTotal': int(notif_pool['Category'].eq('P').sum()),
        'privDone': int((notif_pool['Category'].eq('P') & (notif_pool['status']==1)).sum()),
        'byDistrict': agg_district(notif_pool, is_plant=False),
    },
    'plantation': {
        'totalSchools': len(plant_pool),
        'done': int(plant_pool['status'].sum()),
        'pending': int((plant_pool['status'] == 0).sum()),
        'treesPlanted': int(plant_pool['trees'].sum()),
        'students': int(plant_pool['students'].sum()),
        'teachers': int(plant_pool['teachers'].sum()),
        'participants': int(plant_pool['participants'].sum()),
        'govtTotal': int(plant_pool['Category'].eq('G').sum()),
        'govtDone': int((plant_pool['Category'].eq('G') & (plant_pool['status']==1)).sum()),
        'aidedTotal': int(plant_pool['Category'].eq('A').sum()),
        'aidedDone': int((plant_pool['Category'].eq('A') & (plant_pool['status']==1)).sum()),
        'privTotal': int(plant_pool['Category'].eq('P').sum()),
        'privDone': int((plant_pool['Category'].eq('P') & (plant_pool['status']==1)).sum()),
        'targetTotal': int(target['Target'].sum()),
        'byDistrict': agg_district(plant_pool, is_plant=True),
    },
}

summary_path = os.path.join(OUT, 'summary.json')
if os.path.exists(summary_path):
    with open(summary_path, encoding='utf-8') as f:
        existing = json.load(f)
    if 'quiz' in existing:
        summary['quiz'] = existing['quiz']
    if 'ewaste' in existing:
        summary['ewaste'] = existing['ewaste']
    if 'specialCampaign' in existing:
        summary['specialCampaign'] = existing['specialCampaign']
    if 'examPrep' in existing:
        summary['examPrep'] = existing['examPrep']

with open(summary_path, 'w', encoding='utf-8') as f:
    json.dump(summary, f, ensure_ascii=False, separators=(',', ':'))
print("summary.json written")
