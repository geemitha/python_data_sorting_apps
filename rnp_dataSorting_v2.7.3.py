import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pandas as pd
import re
import os
from decimal import Decimal
import threading

# ----------------- Helper functions -----------------

def safe_read_csv(path, sep=",", dtype=None):
    """Try UTF-8 first, then fall back to Latin-1 if needed."""
    try:
        return pd.read_csv(path, sep=sep, encoding="utf-8", dtype=dtype)
    except UnicodeDecodeError:
        return pd.read_csv(path, sep=sep, encoding="latin1", dtype=dtype)


def format_issn(issn):
    """Format ISSN-like values to NNNN-NNNN, handling weird dashes and spaces."""
    if pd.isna(issn):
        return ''
    s = str(issn)
    # remove whitespace and zero-width chars
    s = re.sub(r'[\s\u200B\u200C\u200D\uFEFF]', '', s)
    # normalize dash characters
    s = re.sub(r'[\u2010-\u2015\u2212]', '-', s)
    # remove all dashes, then reinsert at 4th position
    s = s.replace('-', '')
    return f"{s[:4]}-{s[4:]}" if len(s) == 8 else ''


def normalize_issn_for_csv4(raw):
    """
    CSV4-specific ISSN normaliser:
    - handles numbers that lost leading zeros
    - removes Excel artifacts like ".0"
    - pads numeric ISSNs to 8 chars (zfill)
    - returns formatted NNNN-NNNN or ''
    """
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return ""

    s = str(raw).strip()
    if not s or s.lower() == "nan":
        return ""

    # remove whitespace / zero-width chars
    s = re.sub(r'[\s\u200B\u200C\u200D\uFEFF]', '', s)
    # normalize dash characters
    s = re.sub(r'[\u2010-\u2015\u2212]', '-', s)
    # remove hyphens
    s = s.replace("-", "")

    # handle "1234567.0" style
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]

    # handle scientific notation like "1.2345678E7"
    if re.fullmatch(r"\d+(\.\d+)?[eE][+-]?\d+", s):
        try:
            s = str(int(Decimal(s)))
        except Exception:
            pass

    # keep digits and X (check digit)
    s = re.sub(r"[^0-9Xx]", "", s)

    # pad only if it's purely digits and shorter than 8
    if s.isdigit() and len(s) < 8:
        s = s.zfill(8)

    return format_issn(s)


def first_non_empty(series):
    """Return the first non-empty, non-NaN string from a Series, or ''."""
    s = series.dropna().astype(str)
    s = s[s.str.strip() != ""]
    s = s[s.str.strip().str.lower() != "nan"]
    return s.iloc[0] if not s.empty else ""


def join_unique_issns(series):
    """Join unique, non-empty ISSNs into 'ISSN1;ISSN2' format."""
    vals = [v.strip() for v in series.astype(str)
            if v and str(v).strip() and str(v).strip().lower() != 'nan']
    unique = sorted(set(vals))
    return ';'.join(unique)


def parse_scimago_issns(raw):
    """Parse a SCIMAGO ISSN field into a list of formatted ISSNs (unique, ordered)."""
    seen = []
    for part in str(raw).split(','):
        f = format_issn(part)
        if f and f not in seen:
            seen.append(f)
    return seen


# ----------------- NEW: Template-style export helpers -----------------

# Fix common CP1252 control chars that show up as weird symbols in CSVs
_TEMPLATE_CHAR_MAP = {
    "\u0091": "\u2018",  # left single quote
    "\u0092": "\u2019",  # right single quote
    "\u0093": "\u201C",  # left double quote
    "\u0094": "\u201D",  # right double quote
    "\u0096": "\u2013",  # en dash
    "\u0097": "\u2014",  # em dash
    "\u0085": "\u2026",  # ellipsis
}

def _normalize_text_for_template(x):
    """Cosmetic cleanup only: remove zero-width chars + fix CP1252 control chars."""
    if pd.isna(x):
        return x
    s = str(x)
    s = re.sub(r'[\u200B\u200C\u200D\uFEFF]', '', s)  # remove zero-width/BOM chars
    for bad, good in _TEMPLATE_CHAR_MAP.items():
        s = s.replace(bad, good)
    return s

def normalize_df_for_template(df: pd.DataFrame) -> pd.DataFrame:
    """Apply template-style text normalization across all object columns."""
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == "object":
            out[col] = out[col].map(_normalize_text_for_template)
    return out

def write_csv_like_template(df: pd.DataFrame, path: str):
    """
    Save CSV similar to 'template (3).csv':
    - No UTF-8 BOM
    - Windows-friendly newlines
    - Prefer cp1252 (Excel-friendly). If it can't encode, fall back to utf-8 (no BOM).
    """
    df2 = normalize_df_for_template(df)

    try:
        df2.to_csv(path, index=False, encoding="cp1252", lineterminator="\r\n")
    except UnicodeEncodeError:
        # Fallback (still no BOM)
        df2.to_csv(path, index=False, encoding="utf-8", lineterminator="\r\n")


# ----------------- Core processing -----------------

def process_csv_files(csv1_path, csv2_path, csv3_path, csv4_path, output_path):
    # ---------- CSV 1: CAUL ----------
    df1 = safe_read_csv(csv1_path)
    df1.columns = df1.columns.str.strip().str.lower()

    required1 = {"issn", "eissn", "victoria university", "journal name", "publisher name"}
    if not required1.issubset(df1.columns):
        missing = required1 - set(df1.columns)
        raise ValueError(f"CSV 1 is missing required columns: {', '.join(missing)}")

    # Keep only Victoria University = Y
    df1 = df1[df1["victoria university"].astype(str).str.strip().str.lower() == "y"]

    # Normalise ISSN / eISSN
    df1["issn"] = df1["issn"].apply(format_issn)
    df1["eissn"] = df1["eissn"].apply(format_issn)

    # Stable ID for grouping later
    df1 = df1.reset_index(drop=True)
    df1["journal_id"] = df1.index

    # Expand CAUL rows for matching on print ISSN and eISSN
    base = df1.copy()
    base["issn_for_merge"] = base["issn"]

    eissn_rows = df1[df1["eissn"] != ""].copy()
    eissn_rows["issn_for_merge"] = eissn_rows["eissn"]

    df1_ext = pd.concat([base, eissn_rows], ignore_index=True)
    df1_ext = df1_ext[df1_ext["issn_for_merge"].astype(str).str.strip() != ""]

    # ---------- CSV 2: SCIMAGO ----------
    df2 = safe_read_csv(csv2_path, sep=";")
    df2.columns = df2.columns.str.strip().str.lower()

    if "issn" not in df2.columns:
        raise ValueError("CSV 2 (SCIMAGO) must contain an 'ISSN' column.")

    # Build expanded SCIMAGO table for merging (one ISSN per row)
    expanded = []
    for _, row in df2.iterrows():
        raw_issns = row.get("issn", "")
        for issn_raw in str(raw_issns).split(","):
            f_issn = format_issn(issn_raw)
            if not f_issn:
                continue
            expanded.append({
                "scimago_issn": f_issn,
                "sjr best quartile": row.get("sjr best quartile", ""),
                "categories": re.sub(r"\(Q\d+\)", "", str(row.get("categories", "")).strip()).strip(),
                "open access diamond": row.get("open access diamond", ""),
                "scimago_title": row.get("title", ""),
                "scimago_publisher": row.get("publisher", "")
            })

    df2_expanded = pd.DataFrame(expanded)

    # Merge CAUL + SCIMAGO
    merged = pd.merge(
        df1_ext,
        df2_expanded,
        left_on="issn_for_merge",
        right_on="scimago_issn",
        how="left"
    )

    # ---------- CSV 3: Journal Website (optional) ----------
    if csv3_path:
        df3 = safe_read_csv(csv3_path)
        df3.columns = df3.columns.str.strip().str.lower()

        if not {"issn", "journal website"}.issubset(df3.columns):
            raise ValueError("CSV 3 must contain 'ISSN' and 'Journal Website' columns.")

        df3["issn"] = df3["issn"].apply(format_issn)
        df3 = df3.rename(columns={"issn": "website_issn"})

        merged = pd.merge(
            merged,
            df3[["website_issn", "journal website"]],
            left_on="issn_for_merge",
            right_on="website_issn",
            how="left",
            suffixes=("", "_csv3")
        )

    # ---------- Collapse back to one row per journal_id ----------
    group_cols = {
        "journal name": "first",
        "publisher name": "first",
        "issn": "first",
        "eissn": "first",
        "sjr best quartile": first_non_empty,
        "categories": first_non_empty,
        "open access diamond": first_non_empty,
        "issn_for_merge": join_unique_issns,
    }

    if "journal website" in merged.columns:
        group_cols["journal website"] = first_non_empty
    if "journal website_csv3" in merged.columns:
        group_cols["journal website_csv3"] = first_non_empty

    grouped = merged.groupby("journal_id").agg(group_cols).reset_index(drop=True)

    def combine_issn(row):
        parts = []
        for col in ["issn", "eissn", "issn_for_merge"]:
            val = str(row.get(col, "")).strip()
            if val and val.lower() != "nan":
                for piece in val.split(";"):
                    piece = piece.strip()
                    if piece and piece not in parts:
                        parts.append(piece)
        return ";".join(parts)

    grouped["issn"] = grouped.apply(combine_issn, axis=1)

    def pick_home(r):
        for col in ["journal website", "journal website_csv3"]:
            if col in r.index:
                v = str(r.get(col, "")).strip()
                if v and v.lower() != "nan":
                    return v
        return ""

    grouped["journalHome"] = grouped.apply(pick_home, axis=1)

    # ---------- Main output ----------
    output_df = grouped[[
        "journal name",
        "issn",
        "publisher name",
        "sjr best quartile",
        "categories",
        "open access diamond",
        "journalHome"
    ]].rename(columns={
        "journal name": "title",
        "publisher name": "publisher",
        "sjr best quartile": "ranking",
        "categories": "discipline"
    })

    # Insert agreementType AFTER journalHome (to match required output order)
    insert_pos = output_df.columns.get_loc("journalHome") + 1
    output_df.insert(insert_pos, "agreementType", "Open Access")

    diamond_mask_main = (
        output_df["ranking"].astype(str).str.strip().str.upper().eq("Q1")
        & output_df["open access diamond"].astype(str).str.strip().str.lower().eq("yes")
    )
    output_df.loc[diamond_mask_main, "agreementType"] = "Diamond"

    output_df = output_df.drop(columns=["open access diamond"])

    # Ensure column order for main output
    output_df = output_df[[
        "title",
        "issn",
        "publisher",
        "ranking",
        "discipline",
        "journalHome",
        "agreementType"
    ]]

    # ---------- Collect ISSNs already used in main output ----------
    main_issn_set = set()
    for issn_str in output_df["issn"].astype(str):
        if not issn_str or issn_str.lower() == "nan":
            continue
        for part in issn_str.split(";"):
            part = part.strip()
            if part:
                main_issn_set.add(part)

    # ---------- Extra SCIMAGO-only rows ----------
    diamond_rows = []
    q1_rows = []
    cols = list(output_df.columns)

    for _, row in df2.iterrows():
        issn_list = parse_scimago_issns(row.get("issn", ""))

        # Remove any ISSNs that already appear in main output
        issn_list = [x for x in issn_list if x not in main_issn_set]
        if not issn_list:
            continue

        discipline = re.sub(r"\(Q\d+\)", "", str(row.get("categories", "")).strip()).strip()

        base_row = {
            "title": row.get("title", ""),
            "issn": ";".join(issn_list),
            "publisher": row.get("publisher", ""),
            "ranking": row.get("sjr best quartile", ""),
            "discipline": discipline,
            "journalHome": "",
            "agreementType": "Open Access",
        }

        oa_val = str(row.get("open access diamond", "")).strip().lower()
        q_val = str(row.get("sjr best quartile", "")).strip().upper()

        if oa_val == "yes" and q_val == "Q1":
            r = base_row.copy()
            r["agreementType"] = "Diamond"
            diamond_rows.append(r)
        elif q_val == "Q1":
            q1_rows.append(base_row)

    diamond_df = pd.DataFrame(diamond_rows, columns=cols) if diamond_rows else pd.DataFrame(columns=cols)
    q1_df = pd.DataFrame(q1_rows, columns=cols) if q1_rows else pd.DataFrame(columns=cols)

    final_output = pd.concat([output_df, diamond_df, q1_df], ignore_index=True)

    # ---------- Fill journalHome for Diamond rows using CSV 4 (Submission URL) ----------
    if csv4_path:
        df4 = safe_read_csv(csv4_path, dtype=str)  # keep leading zeros
        df4.columns = df4.columns.str.strip().str.lower()

        if not {"issn", "submission url"}.issubset(df4.columns):
            raise ValueError("CSV 4 must contain 'ISSN' and 'Submission URL' columns.")

        issn_to_url = {}

        for _, r in df4.iterrows():
            raw_issns = r.get("issn", "")
            url = str(r.get("submission url", "")).strip()
            if not url:
                continue

            for part in re.split(r"[;,]\s*", str(raw_issns).strip()):
                f = normalize_issn_for_csv4(part)
                if f and f not in issn_to_url:
                    issn_to_url[f] = url

        def fill_diamond_home(row):
            if str(row.get("agreementType", "")).strip() != "Diamond":
                return row.get("journalHome", "")

            current = str(row.get("journalHome", "")).strip()
            if current and current.lower() != "nan":
                return current

            issn_str = str(row.get("issn", "")).strip()
            if not issn_str or issn_str.lower() == "nan":
                return current

            for part in issn_str.split(";"):
                key = part.strip()
                if not key:
                    continue
                url = issn_to_url.get(key)
                if url:
                    return url

            return current

        final_output["journalHome"] = final_output.apply(fill_diamond_home, axis=1)

    # Final guarantee of required output order
    final_output = final_output[[
        "title",
        "issn",
        "publisher",
        "ranking",
        "discipline",
        "journalHome",
        "agreementType"
    ]]

    final_output = final_output.drop_duplicates().reset_index(drop=True)

    # ✅ CHANGED: save like template (3) (no BOM, Windows-friendly)
    write_csv_like_template(final_output, output_path)


# ----------------- GUI -----------------

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("📊 ISSN Merger Tool")
        self.geometry("820x460")
        self.resizable(True, True)

        pad = {"padx": 10, "pady": 5}

        # CSV 1
        ttk.Label(self, text="CSV 1 (CAUL Data csv file):").grid(row=0, column=0, sticky="w", **pad)
        self.csv1_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.csv1_var, width=70).grid(row=0, column=1, **pad)
        self.btn_csv1 = ttk.Button(self, text="Browse", command=self.pick_csv1)
        self.btn_csv1.grid(row=0, column=2, **pad)

        # CSV 2
        ttk.Label(self, text="CSV 2 (SCIMAGO Data csv file):").grid(row=1, column=0, sticky="w", **pad)
        self.csv2_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.csv2_var, width=70).grid(row=1, column=1, **pad)
        self.btn_csv2 = ttk.Button(self, text="Browse", command=self.pick_csv2)
        self.btn_csv2.grid(row=1, column=2, **pad)

        # CSV 3
        ttk.Label(self, text="CSV 3 (Journal Website csv file):").grid(row=2, column=0, sticky="w", **pad)
        self.csv3_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.csv3_var, width=70).grid(row=2, column=1, **pad)
        self.btn_csv3 = ttk.Button(self, text="Browse", command=self.pick_csv3)
        self.btn_csv3.grid(row=2, column=2, **pad)

        # CSV 4
        ttk.Label(self, text="CSV 4 (Diamond Submission URL csv file):").grid(row=3, column=0, sticky="w", **pad)
        self.csv4_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.csv4_var, width=70).grid(row=3, column=1, **pad)
        self.btn_csv4 = ttk.Button(self, text="Browse", command=self.pick_csv4)
        self.btn_csv4.grid(row=3, column=2, **pad)

        # Output
        ttk.Label(self, text="Output CSV file:").grid(row=4, column=0, sticky="w", **pad)
        self.out_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.out_var, width=70).grid(row=4, column=1, **pad)
        self.btn_out = ttk.Button(self, text="Save As", command=self.pick_output)
        self.btn_out.grid(row=4, column=2, **pad)

        # Run button
        self.run_btn = ttk.Button(self, text="Run", command=self.run)
        self.run_btn.grid(row=5, column=1, sticky="e", **pad)

        # Loading UI
        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(self, textvariable=self.status_var).grid(
            row=6, column=0, columnspan=3, sticky="w", padx=10, pady=(10, 3)
        )

        self.progress = ttk.Progressbar(self, mode="indeterminate")
        self.progress.grid(row=7, column=0, columnspan=3, sticky="ew", padx=10, pady=(0, 10))
        self.progress.grid_remove()

        self.grid_columnconfigure(1, weight=1)

    # ---------- File pickers ----------
    def pick_csv1(self):
        p = filedialog.askopenfilename(filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if p:
            self.csv1_var.set(p)

    def pick_csv2(self):
        p = filedialog.askopenfilename(filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if p:
            self.csv2_var.set(p)

    def pick_csv3(self):
        p = filedialog.askopenfilename(filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if p:
            self.csv3_var.set(p)

    def pick_csv4(self):
        p = filedialog.askopenfilename(filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if p:
            self.csv4_var.set(p)

    def pick_output(self):
        start_dir = os.path.dirname(self.csv1_var.get()) or os.getcwd()
        p = filedialog.asksaveasfilename(
            title="Save output CSV",
            defaultextension=".csv",
            initialdir=start_dir,
            initialfile="merged_output.csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if p:
            self.out_var.set(p)

    # ---------- Busy/Loading helpers ----------
    def _set_busy(self, busy: bool, msg: str = ""):
        widgets = [self.run_btn, self.btn_csv1, self.btn_csv2, self.btn_csv3, self.btn_csv4, self.btn_out]
        if busy:
            for w in widgets:
                w.config(state="disabled")
            self.status_var.set(msg or "Processing… Please wait.")
            self.progress.grid()
            self.progress.start(10)
        else:
            self.progress.stop()
            self.progress.grid_remove()
            for w in widgets:
                w.config(state="normal")
            self.status_var.set(msg or "Ready")

    def _run_worker(self, csv1, csv2, csv3, csv4, out):
        try:
            process_csv_files(csv1, csv2, csv3 or None, csv4 or None, out)
            self.after(0, lambda out_path=out: self._on_success(out_path))
        except Exception as e:
            err_msg = str(e)
            self.after(0, lambda m=err_msg: self._on_error(m))

    def _on_success(self, out):
        self._set_busy(False, "Done ✅")
        messagebox.showinfo("Success", f"Processing complete!\n\nOutput saved to:\n{out}")

    def _on_error(self, err_msg):
        self._set_busy(False, "Failed ❌")
        messagebox.showerror("Error", err_msg)

    # ---------- Run ----------
    def run(self):
        csv1 = self.csv1_var.get()
        csv2 = self.csv2_var.get()
        csv3 = self.csv3_var.get()
        csv4 = self.csv4_var.get()
        out = self.out_var.get()

        if not csv1 or not csv2:
            messagebox.showerror("Missing file", "Please select both CSV 1 (CAUL) and CSV 2 (SCIMAGO).")
            return
        if not out:
            messagebox.showerror("Missing output", "Please choose an output CSV file.")
            return

        self._set_busy(True, "Processing… (don’t close the window)")
        t = threading.Thread(target=self._run_worker, args=(csv1, csv2, csv3, csv4, out), daemon=True)
        t.start()


if __name__ == "__main__":
    App().mainloop()
