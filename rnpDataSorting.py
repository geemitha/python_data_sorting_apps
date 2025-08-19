import pandas as pd

def format_issn(issn):
    """Clean and format ISSN to standard XXXX-XXXX."""
    if pd.isna(issn):
        return ''
    issn = str(issn)
    for ch in ['\u200b', '\u2013', '\u2014', '–', '—']:  # clean invisible and long dashes
        issn = issn.replace(ch, '-')
    issn = issn.replace('-', '').strip()
    issn = ''.join(filter(str.isdigit, issn))  # Remove any non-digit
    return f"{issn[:4]}-{issn[4:]}" if len(issn) == 8 else ''

def process_csv_files(csv1_path, csv2_path, output_path):
    # === Load and clean CSV 1 ===
    df1 = pd.read_csv(csv1_path)
    df1.columns = df1.columns.str.strip().str.lower()

    if 'issn' not in df1.columns or 'eissn' not in df1.columns or 'victoria university' not in df1.columns:
        print("CSV 1 must contain 'ISSN', 'eISSN', and 'Victoria University' columns.")
        return

    # Filter for Victoria University = Y/y
    df1 = df1[df1['victoria university'].astype(str).str.strip().str.lower() == 'y']

    # Format ISSNs
    df1['issn'] = df1['issn'].apply(format_issn)
    df1['eissn'] = df1['eissn'].apply(format_issn)

    # Create duplicate rows from eISSN with "-electronic record"
    eissn_rows = df1[df1['eissn'] != ''].copy()
    eissn_rows['issn'] = eissn_rows['eissn']
    if 'journal name' in eissn_rows.columns:
        eissn_rows['journal name'] = eissn_rows['journal name'] + " -electronic record"

    # Combine original and eISSN records
    df1_extended = pd.concat([df1, eissn_rows], ignore_index=True)
    df1_extended = df1_extended[df1_extended['issn'].notna() & (df1_extended['issn'].str.strip() != '')]

    # === Load and prepare CSV 2 ===
    df2 = pd.read_csv(csv2_path, sep=';')
    df2.columns = df2.columns.str.strip().str.lower()

    if 'issn' not in df2.columns:
        print("CSV 2 must contain a column named 'ISSN'.")
        return

    # Explode multi-ISSN rows in CSV 2
    exploded_rows = []
    for _, row in df2.iterrows():
        raw_issns = str(row['issn']).split(',')
        formatted_issns = [format_issn(issn) for issn in raw_issns if format_issn(issn)]
        for issn in formatted_issns:
            exploded_rows.append({
                'issn': issn,
                'sjr best quartile': row.get('sjr best quartile', ''),
                'categories': str(row.get('categories', '')).replace('(Q1)', '').strip()
            })

    df2_expanded = pd.DataFrame(exploded_rows)

    # === Merge: LEFT JOIN ===
    merged = pd.merge(
        df1_extended,
        df2_expanded,
        on='issn',
        how='left'  # keeps all journals from input_file1
    )

    # === Select and rename output columns ===
    output_df = merged[[col for col in merged.columns if col in [
        'journal name', 'issn', 'publisher name', 'journal website', 'sjr best quartile', 'categories'
    ]]].rename(columns={
        'journal name': 'Journal Name',
        'issn': 'ISSN',
        'publisher name': 'Publisher Name',
        'journal website': 'Journal Website',
        'sjr best quartile': 'SJR Best Quartile',
        'categories': 'Categories'
    })

    output_df.to_csv(output_path, index=False)
    print(f"✅ Output saved to: {output_path}")

# === Usage ===
csv1_file = 'input_file1.csv'
csv2_file = 'input_file2.csv'
output_file = 'merged_output.csv'
process_csv_files(csv1_file, csv2_file, output_file)
