import os
import pandas as pd

# ---------- CONFIG ----------
INPUT_FILENAME = "CAUL_OA_Title_List-3.xlsx"   # now using Excel file
OUTPUT_FILENAME = "caul_input_processed.csv"             # output stays CSV
# ----------------------------


def clean_issn(value):
    """
    Clean an ISSN/eISSN string:
    - ensure it's a string
    - remove different dash types and stray 'Â'
    - trim spaces
    """
    if not isinstance(value, str):
        return ""

    return (
        value.replace("-", "")   # normal hyphen
             .replace("–", "")   # en dash
             .replace("—", "")   # em dash
             .replace("Â", "")   # weird encoding artifact
             .strip()
    )


def process_caul_issn():
    # Work from same folder as this script
    base_dir = os.path.dirname(os.path.abspath(__file__))
    input_path = os.path.join(base_dir, INPUT_FILENAME)
    output_path = os.path.join(base_dir, OUTPUT_FILENAME)

    # ----- Read Excel instead of CSV -----
    df = pd.read_excel(input_path, dtype=str)

    # Ensure required columns exist
    required_cols = ["Journal Name", "ISSN", "eISSN"]
    for col in required_cols:
        if col not in df.columns:
            raise KeyError(f"Expected column '{col}' not found. Columns: {list(df.columns)}")

    # Replace NaN with empty strings
    df["ISSN"] = df["ISSN"].fillna("")
    df["eISSN"] = df["eISSN"].fillna("")

    # Clean all ISSN variants
    df["ISSN_clean"] = df["ISSN"].apply(clean_issn)
    df["eISSN_clean"] = df["eISSN"].apply(clean_issn)

    # Merge into one Issn column
    def merge_values(row):
        issn = row["ISSN_clean"]
        eissn = row["eISSN_clean"]

        # Both present → eISSN first, then ISSN
        if issn and eissn:
            return f"{eissn};{issn}"
        if issn:
            return issn
        if eissn:
            return eissn
        return ""

    df["Issn"] = df.apply(merge_values, axis=1)

    # Drop old columns
    df = df.drop(columns=["ISSN", "eISSN", "ISSN_clean", "eISSN_clean"])

    # Reorder columns
    new_cols = ["Journal Name", "Issn"]
    for col in df.columns:
        if col not in new_cols:
            new_cols.append(col)
    df = df[new_cols]

    # Save final CSV
    df.to_csv(output_path, index=False, encoding="utf-8-sig")

    print(f"Done! Processed file saved as:\n{output_path}")


if __name__ == "__main__":
    process_caul_issn()
