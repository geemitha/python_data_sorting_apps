import pandas as pd
import re
import argparse
import os


def safe_read_csv(path, sep=';'):
    """
    Safely read a CSV file, trying UTF-8 first, then Latin-1.
    Default separator is ';' (as Scimago exports often use it).
    """
    try:
        return pd.read_csv(path, sep=sep, encoding='utf-8')
    except UnicodeDecodeError:
        return pd.read_csv(path, sep=sep, encoding='latin1')


def format_issn(issn):
    """
    Normalize and format ISSN into the form '1234-5678'.
    Returns '' if the value cannot be treated as a valid 8-digit ISSN.
    """
    if pd.isna(issn):
        return ''
    s = str(issn)

    # Remove invisible or special spaces
    s = re.sub(r'[\s\u200B\u200C\u200D\uFEFF]', '', s)

    # Normalize various dash characters to '-'
    s = re.sub(r'[\u2010-\u2015\u2212]', '-', s)

    # Remove all dashes to standardize
    s = s.replace('-', '')

    # Reinsert dash if 8 digits
    return f"{s[:4]}-{s[4:]}" if len(s) == 8 else ''


def clean_categories(val):
    """
    Remove '(Q1)', '(Q2)', etc. from the categories string,
    and trim spaces.
    """
    return re.sub(r'\(Q\d+\)', '', str(val).strip()).strip()


def find_col(df, name):
    """
    Case-insensitive lookup for a column in df.
    Returns the actual column name if found, else None.
    """
    matches = [c for c in df.columns if c.strip().lower() == name.lower()]
    return matches[0] if matches else None


def process_csv2(input_path):
    """
    Process the Scimago CSV:
    - Read the CSV (semicolon separated)
    - Clean & explode ISSNs (if multiple ISSNs in one cell)
    - Clean 'categories' (remove '(Q1)' etc)
    - Keep ALL original columns
    - Sort by ISSN, then quartile, then categories (when present)
    """
    df2 = safe_read_csv(input_path, sep=';')

    # Keep original column names; just strip whitespace around them
    df2.columns = [c.strip() for c in df2.columns]

    issn_col = find_col(df2, 'issn')
    if not issn_col:
        raise ValueError("CSV 2 must contain an 'ISSN' column (any case).")

    categories_col = find_col(df2, 'categories')
    quartile_col = find_col(df2, 'sjr best quartile')

    exploded_rows = []

    for _, row in df2.iterrows():
        raw_issns = str(row[issn_col]).split(',')

        # Normalize each ISSN
        formatted_issns = [format_issn(x) for x in raw_issns]
        formatted_issns = [x for x in formatted_issns if x]  # drop invalid

        if not formatted_issns:
            continue

        # Clean categories if present
        if categories_col is not None:
            categories_clean = clean_categories(row[categories_col])
        else:
            categories_clean = ''

        # Keep quartile value as-is
        quartile_val = row[quartile_col] if quartile_col is not None else ''

        # For each ISSN, duplicate the whole row but with a single cleaned ISSN
        for issn in formatted_issns:
            new_row = row.to_dict()          # keep ALL original columns
            new_row[issn_col] = issn         # overwrite ISSN with cleaned single ISSN

            if categories_col is not None:
                new_row[categories_col] = categories_clean
            if quartile_col is not None:
                new_row[quartile_col] = quartile_val

            exploded_rows.append(new_row)

    out = pd.DataFrame(exploded_rows)

    # Sort by ISSN, then quartile order (Q1..Q4), then categories (if they exist)
    q_order = {'Q1': 1, 'Q2': 2, 'Q3': 3, 'Q4': 4}

    issn_col = find_col(out, 'issn')  # re-detect, just to be safe
    sort_cols = [issn_col]

    quartile_col = find_col(out, 'sjr best quartile')
    categories_col = find_col(out, 'categories')

    if quartile_col is not None:
        out['__q__'] = out[quartile_col].map(q_order).fillna(99)
        sort_cols.append('__q__')

    if categories_col is not None:
        sort_cols.append(categories_col)

    out = out.sort_values(by=sort_cols, na_position='last')

    if '__q__' in out.columns:
        out = out.drop(columns='__q__')

    out = out.reset_index(drop=True)
    return out


def process_second_csv(path):
    """
    Process the second CSV that contains ISSN and eISSN.
    - Reads the CSV
    - Normalizes ISSN and eISSN
    - Explodes rows so each row has a single 'match_issn' used for joining
    - Keeps ALL original columns from the second CSV
    """
    # CAUL file is comma-separated, so use sep=','
    df = safe_read_csv(path, sep=',')
    df.columns = [c.strip() for c in df.columns]
    ...


    issn_col = find_col(df, 'issn')
    eissn_col = find_col(df, 'eissn')

    if not issn_col and not eissn_col:
        raise ValueError("Second CSV must contain at least one of 'ISSN' or 'eISSN' columns.")

    records = []

    for _, row in df.iterrows():
        issns = []

        if issn_col:
            val = format_issn(row[issn_col])
            if val:
                issns.append(val)

        if eissn_col:
            val = format_issn(row[eissn_col])
            if val:
                issns.append(val)

        # unique ISSNs for this row
        issns = list(set(issns))

        if not issns:
            continue

        for iss in issns:
            new_row = row.to_dict()
            new_row['match_issn'] = iss
            records.append(new_row)

    return pd.DataFrame(records)


def auto_find_csv(search_dir=None):
    """
    Automatically pick a CSV file from a folder,
    preferring names containing 'scimago' or 'scimagojr',
    then choosing the newest by modification time.
    """
    search_dir = search_dir or os.path.dirname(os.path.abspath(__file__))
    files = [f for f in os.listdir(search_dir) if f.lower().endswith('.csv')]
    if not files:
        return None

    preferred = [f for f in files if any(k in f.lower() for k in ('scimago', 'scimagojr'))]
    candidates = preferred or files
    candidates_full = [os.path.join(search_dir, f) for f in candidates]

    # Newest by modification time
    return max(candidates_full, key=os.path.getmtime)


def main():
    ap = argparse.ArgumentParser(description="Prepare/expand Scimago CSV and compare with another CSV by ISSN.")
    ap.add_argument('input', nargs='?', help="Path to CSV 2 (Scimago) file")
    ap.add_argument('-s', '--second', help="Path to second CSV with ISSN/eISSN to compare")
    ap.add_argument('-o', '--output', help="Path to write cleaned/expanded Scimago CSV")
    ap.add_argument('--common-output', help="Path to write common rows (inner join by ISSN)")
    args = ap.parse_args()

    # If no input provided, try to auto-detect a CSV in the script folder
    in_path = args.input or auto_find_csv(os.path.dirname(os.path.abspath(__file__)))
    if not in_path:
        print("No CSV files found in the script folder.")
        return

    # Default output path: same name + '_processed.csv'
    output = args.output or os.path.splitext(in_path)[0] + "_processed.csv"

    # 1) Process Scimago CSV
    df_scimago = process_csv2(in_path)
    df_scimago.to_csv(output, index=False, encoding='utf-8-sig')

    print(f"Scimago input:   {in_path}")
    print(f"Scimago output:  {output}")

    # 2) If second CSV is supplied, process and compare
    if args.second:
        second_path = args.second
        df_second = process_second_csv(second_path)

        # Prepare Scimago for matching
        df_scimago_match = df_scimago.copy()
        scimago_issn_col = find_col(df_scimago_match, 'issn')
        if not scimago_issn_col:
            raise ValueError("Processed Scimago file has no ISSN column to match on.")

        df_scimago_match['match_issn'] = df_scimago_match[scimago_issn_col]

        # Inner join: only common ISSNs
        common = df_second.merge(
            df_scimago_match,
            on='match_issn',
            how='inner',
            suffixes=('_file2', '_scimago')
        )

        common_output = args.common_output or os.path.splitext(in_path)[0] + "_common_with_second.csv"
        common.to_csv(common_output, index=False, encoding='utf-8-sig')

        print(f"Second CSV:      {second_path}")
        print(f"Common output:   {common_output}")
        print(f"Common rows:     {len(common)}")


if __name__ == '__main__':
    main()


# # Just clean Scimago (old behaviour)
# python scimago_clean_compare.py "scimagojr 2024 (3) - Copy.csv"

# # Clean Scimago + compare with second CSV
# python compaire_schimago_n_Caul.py "scimagojr 2024 (3) - Copy.csv" -s "CAUL_OA_Title_List(Title List).csv"

# # Optionally control output paths
# python scimago_clean_compare.py "scimagojr 2024 (3) - Copy.csv" \
#   -s "my_journals.csv" \
#   -o "scimago_processed.csv" \
#   --common-output "common_issn.csv"
