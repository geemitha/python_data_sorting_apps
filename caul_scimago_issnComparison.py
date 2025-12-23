import os
import re
import pandas as pd

# ---------------- CONFIG ----------------
# Change these if your filenames differ
SCIMAGO_INPUT = "scimagojr 2024 (3) - Copy.csv"   # original or cleaned Scimago file
CAUL_INPUT    = "CAUL_OA_Title_List-3.xlsx"       # original CAUL Excel (or cleaned CAUL file)
# ----------------------------------------


def clean_issn(value: str) -> str:
    """
    Clean an ISSN/eISSN string to just the 8 digits:

    - ensure it's a string
    - normalise odd characters (Â, en dash, em dash)
    - strip everything except digits
    - if we can find at least 8 digits, use the first 8 as the ISSN
    """
    if not isinstance(value, str):
        return ""

    # Normalise some common weird chars
    value = (
        value.replace("Â", "")
             .replace("–", "-")
             .replace("—", "-")
             .strip()
    )

    # Keep ONLY digits
    digits = re.findall(r"\d", value)
    if len(digits) < 8:
        return ""  # not a valid ISSN

    # Use the first 8 digits as the ISSN
    return "".join(digits[:8])


def split_issn_to_set(raw_val: str) -> set:
    """
    Take a semicolon-separated ISSN string and return a set of cleaned ISSNs.
    Example: "ISSN 1234-5678; 8765–4321 (Online)" -> {"12345678", "87654321"}
    """
    if not isinstance(raw_val, str):
        raw_val = "" if pd.isna(raw_val) else str(raw_val)

    parts = [p.strip() for p in raw_val.split(";") if p.strip()]
    cleaned = {clean_issn(p) for p in parts if clean_issn(p)}
    return cleaned


# ---------------- CAUL PROCESSING ----------------

def process_caul() -> pd.DataFrame:
    """
    Read the CAUL Excel and produce a DataFrame with:
    - 'Journal Name'
    - 'Issn' column in eISSN;ISSN format (cleaned, 8-digit, semicolon separated)
    - plus all original columns
    """
    base_dir = os.path.dirname(os.path.abspath(__file__))
    input_path = os.path.join(base_dir, CAUL_INPUT)

    df = pd.read_excel(input_path, dtype=str)

    # Ensure required columns exist
    required_cols = ["Journal Name", "ISSN", "eISSN"]
    for col in required_cols:
        if col not in df.columns:
            raise KeyError(
                f"Expected column '{col}' not found in CAUL file. "
                f"Columns present: {list(df.columns)}"
            )

    # Replace NaN with empty strings
    df["ISSN"] = df["ISSN"].fillna("")
    df["eISSN"] = df["eISSN"].fillna("")

    # Clean all ISSN variants
    df["ISSN_clean"] = df["ISSN"].apply(clean_issn)
    df["eISSN_clean"] = df["eISSN"].apply(clean_issn)

    # Merge into one Issn column, eISSN first then ISSN, separated by ';'
    def merge_values(row):
        issn = row["ISSN_clean"]
        eissn = row["eISSN_clean"]

        if issn and eissn:
            return f"{eissn};{issn}"
        if issn:
            return issn
        if eissn:
            return eissn
        return ""

    df["Issn"] = df.apply(merge_values, axis=1)

    # Drop helper columns
    df = df.drop(columns=["ISSN_clean", "eISSN_clean"])

    # Reorder columns to put Journal Name and Issn first
    new_cols = ["Journal Name", "Issn"]
    for col in df.columns:
        if col not in new_cols:
            new_cols.append(col)

    df = df[new_cols]

    return df


# ---------------- SCIMAGO PROCESSING ----------------

def process_scimago() -> pd.DataFrame:
    """
    Read the Scimago CSV and return a DataFrame with a merged 'Issn' column.

    Any column whose name contains 'issn' (case-insensitive) is treated as an ISSN-like
    column; values from all such columns are joined with ';' per row.
    """
    base_dir = os.path.dirname(os.path.abspath(__file__))
    input_path = os.path.join(base_dir, SCIMAGO_INPUT)

    # If this is a cleaned CSV instead of the raw semicolon file, you can change sep to ','
    df = pd.read_csv(input_path, sep=";", dtype=str)

    # Find all possible ISSN-like columns
    candidates = [c for c in df.columns if "issn" in c.lower()]

    if not candidates:
        raise KeyError(
            f"No ISSN-like columns found in Scimago file. "
            f"Columns present: {list(df.columns)}"
        )

    # Build a single Issn column by joining all ISSN-like columns with ';'
    def combine_issns(row):
        parts = []
        for c in candidates:
            val = row.get(c, "")
            if pd.isna(val):
                val = ""
            val = str(val).strip()
            if val:
                parts.append(val)
        return ";".join(parts)

    df["Issn"] = df.apply(combine_issns, axis=1)

    return df


# ---------------- COMMON ISSN OUTPUT ----------------

def create_common_issn_output(scimago_df: pd.DataFrame, caul_df: pd.DataFrame):
    """
    Build a single output with the common ISSNs, in 'issn;issn' format from CAUL side.

    - For each CAUL row, split its Issn string, clean each ISSN, and see if any
      match any cleaned ISSN in the Scimago merged Issn column.
    - Output: common_issn_output.csv with:
        * Journal Name (from CAUL)
        * Issn (CAUL's eISSN;ISSN format)
    - No deduplication: all matching CAUL rows are kept.
    """
    # Build a global set of all cleaned ISSNs in Scimago
    scimago_all = set()
    for raw in scimago_df["Issn"].fillna("").astype(str):
        scimago_all.update(split_issn_to_set(raw))

    # Mask CAUL rows whose Issn set intersects with Scimago ISSNs
    def has_common(raw_issn: str) -> bool:
        row_set = split_issn_to_set(raw_issn)
        return bool(row_set & scimago_all)

    mask = caul_df["Issn"].apply(has_common)

    common_df = caul_df.loc[mask, ["Journal Name", "Issn"]].copy()

    base_dir = os.path.dirname(os.path.abspath(__file__))
    output_path = os.path.join(base_dir, "common_issn_output.csv")

    common_df.to_csv(output_path, index=False, encoding="utf-8-sig")

    print("Common ISSN output created:")
    print(f"  File: {output_path}")
    print(f"  Rows: {len(common_df)}")


# ---------------- MAIN ----------------

def main():
    print("Reading and processing CAUL file...")
    caul_df = process_caul()

    print("Reading and processing Scimago file...")
    scimago_df = process_scimago()

    print("Finding common ISSNs and writing single output...")
    create_common_issn_output(scimago_df, caul_df)
    print("All done.")


if __name__ == "__main__":
    main()
