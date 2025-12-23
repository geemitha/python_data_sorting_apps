# match_spreadsheets.py
# ------------------------------------------------------------
# Requirements: pandas, openpyxl (or xlrd/xlsxwriter via pandas)
#   pip install pandas openpyxl xlsxwriter
#
# How to run:
#   python match_spreadsheets.py
#   (Edit the file paths below or pass them in however you like.)
# ------------------------------------------------------------

import pandas as pd
import re
from difflib import SequenceMatcher
from pathlib import Path

# ----------------- CONFIG -----------------
FILE1_PATH = "file1.xlsx"  # first XLSX (has Title, Content Year)
FILE2_PATH = "file2.xlsx"  # second XLSX (has source_document_title, document_year)

# Fuzzy match acceptance threshold (0.0 - 1.0)
FUZZY_THRESHOLD = 0.90

# Output files
OUT_FROM_FILE1 = "filtered_from_file1.xlsx"
OUT_FROM_FILE2 = "filtered_from_file2.xlsx"
# ------------------------------------------


# ---------- Utilities ----------
def normalize_colnames(cols):
    return [re.sub(r'\s+', ' ', str(c)).strip().lower() for c in cols]

def normalize_title(s):
    if pd.isna(s):
        return None
    s = str(s).lower().strip()
    s = re.sub(r'[-_]+', ' ', s)
    s = re.sub(r'\s+', ' ', s)
    s = re.sub(r'[^\w\s]', '', s)  # remove punctuation
    return s

def normalize_year(y):
    if pd.isna(y):
        return None
    s = str(y).strip()
    m = re.search(r'(19|20)\d{2}', s)
    if m:
        return int(m.group(0))
    try:
        return int(float(s))
    except:
        return None

def best_fuzzy_match(target_norm, candidate_norm_list):
    """Return (best_norm_title, score)."""
    best_title = None
    best_score = 0.0
    for cand in candidate_norm_list:
        if cand is None:
            continue
        score = SequenceMatcher(None, target_norm, cand).ratio()
        if score > best_score:
            best_title = cand
            best_score = score
    return best_title, best_score

def find_col(df_cols, wanted_variants):
    """
    Find a column header that matches any of the variants.
    Accepts exact normalized match first; then 'contains'.
    """
    cols_norm = normalize_colnames(df_cols)
    lookup = {c_norm: orig for c_norm, orig in zip(cols_norm, df_cols)}
    wanted_norms = [re.sub(r'\s+', ' ', w).strip().lower() for w in wanted_variants]

    # exact first
    for wn in wanted_norms:
        if wn in lookup:
            return lookup[wn]

    # contains fallback
    for wn in wanted_norms:
        for c_norm, orig in lookup.items():
            if wn in c_norm:
                return orig
    return None

def require_columns_or_die(df1, df2):
    # file1 needs Title + Content Year
    title_col_1 = find_col(df1.columns, ["title"])
    year_col_1  = find_col(df1.columns, ["content year", "content_year", "contentyear", "year"])

    # file2 needs source_document_title + document_year
    src_title_col_2 = find_col(df2.columns, [
        "source_document_title", "source document title", "document title", "title"
    ])
    doc_year_col_2  = find_col(df2.columns, ["document_year", "document year", "year"])

    missing = []
    if title_col_1 is None: missing.append("Title (in file1)")
    if year_col_1 is None:  missing.append("Content Year (in file1)")
    if src_title_col_2 is None: missing.append("source_document_title (in file2)")
    if doc_year_col_2 is None:  missing.append("document_year (in file2)")

    if missing:
        raise ValueError(
            "Could not find required column(s): "
            + ", ".join(missing)
            + ". Please check your headers."
        )

    return title_col_1, year_col_1, src_title_col_2, doc_year_col_2


# ---------- Main ----------
def main(file1_path, file2_path):
    # Load
    df1 = pd.read_excel(file1_path)
    df2 = pd.read_excel(file2_path)

    # Verify columns and capture originals
    title_col_1, year_col_1, src_title_col_2, doc_year_col_2 = require_columns_or_die(df1, df2)

    # Keep copies to preserve originals
    f1 = df1.copy()
    f2 = df2.copy()

    # Build normalized keys
    f1["__norm_title"] = f1[title_col_1].apply(normalize_title)
    f1["__norm_year"]  = f1[year_col_1].apply(normalize_year)
    f1["__key"] = f1["__norm_title"].astype(str) + "|" + f1["__norm_year"].astype(str)

    f2["__norm_title"] = f2[src_title_col_2].apply(normalize_title)
    f2["__norm_year"]  = f2[doc_year_col_2].apply(normalize_year)
    f2["__key"] = f2["__norm_title"].astype(str) + "|" + f2["__norm_year"].astype(str)

    # ---------------- Exact matches ----------------
    exact = pd.merge(
        f1, f2,
        on="__key",
        how="inner",
        suffixes=("_file1", "_file2")
    )
    exact["_match_type"] = "exact"
    exact["_fuzzy_score"] = 1.0

    # ---------------- Fuzzy matches (for df1 rows not matched) ----------------
    matched_keys = set(exact["__key"].unique())
    f1_unmatched = f1[~f1["__key"].isin(matched_keys)].copy()

    # Group f2 normalized titles by year to prune fuzzy search
    f2_year_to_titles = f2.groupby("__norm_year")["__norm_title"].apply(list).to_dict()

    fuzzy_rows = []  # will collect dicts for assembly
    for idx, row in f1_unmatched.iterrows():
        n_title = row["__norm_title"]
        n_year  = row["__norm_year"]
        if n_title is None or pd.isna(n_year):
            continue
        candidates = f2_year_to_titles.get(n_year, [])
        best_norm_title, score = best_fuzzy_match(n_title, candidates)
        if best_norm_title and score >= FUZZY_THRESHOLD:
            # fetch corresponding f2 rows (could be >1 if duplicates)
            matches_f2 = f2[(f2["__norm_title"] == best_norm_title) & (f2["__norm_year"] == n_year)]
            for _, r2 in matches_f2.iterrows():
                # Build one combined record manually to avoid duplicate-column reindex issues
                rec = {}

                # Include all original f1 columns (with _file1 suffix to keep unique)
                for c in df1.columns:
                    rec[f"{c}_file1"] = row[c]

                # Include all original f2 columns (with _file2 suffix)
                for c in df2.columns:
                    rec[f"{c}_file2"] = r2[c]

                # Helpful meta
                rec["_match_type"] = "fuzzy"
                rec["_fuzzy_score"] = score
                rec["__key"] = str(row["__key"])
                rec["__norm_title"] = n_title
                rec["__norm_year"] = n_year

                fuzzy_rows.append(rec)

    fuzzy = pd.DataFrame(fuzzy_rows)

    # If we have exact matches, build them into the same unified column pattern
    # so concatenation is clean and indices/labels are unique.
    if not exact.empty:
        exact_norm = []

        for _, r in exact.iterrows():
            rec = {}
            # Pack f1 originals with _file1 suffix
            for c in df1.columns:
                rec[f"{c}_file1"] = r.get(f"{c}_file1", r[c] if c in r.index else None)
            # Pack f2 originals with _file2 suffix
            for c in df2.columns:
                rec[f"{c}_file2"] = r.get(f"{c}_file2", r[c] if c in r.index else None)

            rec["_match_type"] = "exact"
            rec["_fuzzy_score"] = 1.0
            rec["__key"] = r["__key"]
            rec["__norm_title"] = r.get("__norm_title_file1", r.get("__norm_title", None))
            rec["__norm_year"] = r.get("__norm_year_file1", r.get("__norm_year", None))

            exact_norm.append(rec)

        exact_df = pd.DataFrame(exact_norm)
    else:
        exact_df = pd.DataFrame(columns=[f"{c}_file1" for c in df1.columns] +
                                        [f"{c}_file2" for c in df2.columns] +
                                        ["_match_type", "_fuzzy_score", "__key", "__norm_title", "__norm_year"])

    # Combine exact + fuzzy (now columns are unique by construction)
    combined = pd.concat([exact_df, fuzzy], ignore_index=True, sort=False)

    if combined.empty:
        print("No matches found (exact or fuzzy). No output files written.")
        return

    # ---------- Build the two outputs ----------
    # From file1 perspective: show all original file1 columns (no suffix in final) + chosen columns from file2
    f1_cols_out = [f"{c}_file1" for c in df1.columns]
    f2_cols_out_pref = []  # prioritize file2's title/year first (if they exist)
    if f"source_document_title_file2" in combined.columns:
        f2_cols_out_pref.append("source_document_title_file2")
    if f"document_year_file2" in combined.columns:
        f2_cols_out_pref.append("document_year_file2")

    # Then add the rest of file2 columns
    f2_cols_all = [f"{c}_file2" for c in df2.columns]
    # Keep uniqueness while preserving preference order
    seen = set(f2_cols_out_pref)
    f2_cols_tail = [c for c in f2_cols_all if c not in seen]
    out1_cols = f1_cols_out + f2_cols_out_pref + f2_cols_tail + ["_match_type", "_fuzzy_score"]

    out_from_file1 = combined[out1_cols].copy()
    # Rename *_file1 back to original names for readability
    out_from_file1.rename(columns={f"{c}_file1": c for c in df1.columns}, inplace=True)

    # From file2 perspective: show all original file2 columns + chosen columns from file1
    f2_cols_out = [f"{c}_file2" for c in df2.columns]
    f1_cols_out_pref = []
    if f"{title_col_1}_file1" in combined.columns:
        f1_cols_out_pref.append(f"{title_col_1}_file1")
    if f"{year_col_1}_file1" in combined.columns:
        f1_cols_out_pref.append(f"{year_col_1}_file1")

    f1_cols_all = [f"{c}_file1" for c in df1.columns]
    seen2 = set(f1_cols_out_pref)
    f1_cols_tail = [c for c in f1_cols_all if c not in seen2]
    out2_cols = f2_cols_out + f1_cols_out_pref + f1_cols_tail + ["_match_type", "_fuzzy_score"]

    out_from_file2 = combined[out2_cols].copy()
    out_from_file2.rename(columns={f"{c}_file2": c for c in df2.columns}, inplace=True)

    # Save
    out1_path = Path(OUT_FROM_FILE1)
    out2_path = Path(OUT_FROM_FILE2)

    with pd.ExcelWriter(out1_path, engine="xlsxwriter") as writer:
        out_from_file1.to_excel(writer, index=False, sheet_name="matches_from_file1")

    with pd.ExcelWriter(out2_path, engine="xlsxwriter") as writer:
        out_from_file2.to_excel(writer, index=False, sheet_name="matches_from_file2")

    print(f"✓ Wrote {out1_path.resolve()}")
    print(f"✓ Wrote {out2_path.resolve()}")


if __name__ == "__main__":
    main(FILE1_PATH, FILE2_PATH)
