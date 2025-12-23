import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pandas as pd
import re
import os
import requests
import time
import math
import threading

# ----------------- OpenAlex configuration -----------------

OPENALEX_BASE_URL = "https://api.openalex.org/sources"
OPENALEX_REQUEST_DELAY = 0.2  # polite delay between *new* ISSN API calls (seconds)


def is_empty(val):
    """Return True if a value is NaN or an empty string after stripping."""
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    return str(val).strip() == ""


def clean_single_issn(raw):
    """
    Normalise one ISSN string for OpenAlex lookup:
    - strip spaces
    - replace weird hyphens with a normal hyphen
    - keep only patterns that look like dddd-dddd or dddddddd
    """
    if is_empty(raw):
        return None

    s = str(raw).strip()

    # Replace common weird dash characters with normal hyphen
    for bad_dash in ["–", "—", "-", "−", "Â–"]:
        s = s.replace(bad_dash, "-")

    # If it's 4-4 with hyphen, keep as is
    if len(s) == 9 and s[4] == "-":
        return s

    # If it's 8 digits with no hyphen, auto-insert
    if len(s) == 8 and s.isdigit():
        return s[:4] + "-" + s[4:]

    return s or None


def split_issns(issn_field):
    """
    Take a field like '0162-1424;1545-0856' and return a list of cleaned ISSNs.
    """
    if is_empty(issn_field):
        return []

    parts = str(issn_field).split(";")
    cleaned = []
    for p in parts:
        c = clean_single_issn(p)
        if c:
            cleaned.append(c)

    # de-duplicate while preserving order
    seen = set()
    unique = []
    for c in cleaned:
        if c not in seen:
            seen.add(c)
            unique.append(c)
    return unique


class OpenAlexLookup:
    """
    Helper with a cache so we only call OpenAlex once per ISSN.
    """

    def __init__(self, base_url=OPENALEX_BASE_URL, delay=OPENALEX_REQUEST_DELAY):
        self.base_url = base_url
        self.delay = delay
        self.cache = {}  # issn -> homepage_url or None

    def lookup_homepage(self, issn):
        """
        Return homepage_url for a given ISSN, or None if not found.
        Uses a local cache to avoid duplicate API calls.
        """
        if issn in self.cache:
            return self.cache[issn]

        params = {"filter": f"issn:{issn}"}
        try:
            resp = requests.get(self.base_url, params=params, timeout=20)
        except Exception as e:
            print(f"[OpenAlex WARN] Request error for ISSN {issn}: {e}")
            self.cache[issn] = None
            return None

        if resp.status_code != 200:
            print(f"[OpenAlex WARN] Non-200 status for ISSN {issn}: {resp.status_code}")
            self.cache[issn] = None
            return None

        data = resp.json()
        results = data.get("results", [])
        if not results:
            # No journal found for that ISSN
            self.cache[issn] = None
            return None

        # Take the first matching source
        source = results[0]
        homepage_url = source.get("homepage_url") or source.get("id")

        if not homepage_url:
            self.cache[issn] = None
        else:
            self.cache[issn] = homepage_url

        # be polite to the API whenever we do a real network call
        time.sleep(self.delay)
        return homepage_url


# ----------------- Helper functions -----------------

def safe_read_csv(path, sep=","):
    """Try UTF-8 first, then fall back to Latin-1 if needed."""
    try:
        return pd.read_csv(path, sep=sep, encoding="utf-8")
    except UnicodeDecodeError:
        return pd.read_csv(path, sep=sep, encoding="latin1")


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


def first_non_empty(series):
    """Return the first non-empty, non-NaN string from a Series, or ''."""
    s = series.dropna().astype(str)
    s = s[s.str.strip() != ""]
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


# ----------------- Core processing -----------------

def process_csv_files(csv1_path, csv2_path, csv3_path, output_path):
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
                "categories": re.sub(
                    r"\(Q\d+\)",
                    "",
                    str(row.get("categories", "")).strip()
                ).strip(),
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

        # Keep CAUL 'journal website' and add CSV3 as 'journal website_csv3'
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
        "issn_for_merge": join_unique_issns,
    }

    # CAUL website if present
    if "journal website" in merged.columns:
        group_cols["journal website"] = first_non_empty

    # CSV3 website if present
    if "journal website_csv3" in merged.columns:
        group_cols["journal website_csv3"] = first_non_empty

    grouped = merged.groupby("journal_id").agg(group_cols).reset_index(drop=True)

    # Build combined ISSN column like "1234-5678;8765-4321"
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

    # Decide journalHome: prefer CAUL, then CSV3
    def pick_home(r):
        for col in ["journal website", "journal website_csv3"]:
            if col in r.index:
                v = str(r.get(col, "")).strip()
                if v and v.lower() != "nan":
                    return v
        return ""

    grouped["journalHome"] = grouped.apply(pick_home, axis=1)

    # ---------- Main output (CAUL + SCIMAGO merged) ----------
    output_df = grouped[[
        "journal name",
        "issn",
        "publisher name",
        "sjr best quartile",
        "categories",
        "journalHome"
    ]].rename(columns={
        "journal name": "title",
        "publisher name": "publisher",
        "sjr best quartile": "ranking",
        "categories": "discipline"
    })

    # Insert status column before journalHome → default "Open Access"
    insert_pos = output_df.columns.get_loc("journalHome")
    output_df.insert(insert_pos, "status", "Open Access")

    # ---------- Collect ISSNs already used in main output ----------
    main_issn_set = set()
    for issn_str in output_df["issn"].astype(str):
        if not issn_str or issn_str.lower() == "nan":
            continue
        for part in issn_str.split(";"):
            part = part.strip()
            if part:
                main_issn_set.add(part)

    # ---------- Extra SCIMAGO-only rows: OA Diamond = Yes & Q1 ----------
    oa_rows = []
    q1_rows = []

    for _, row in df2.iterrows():
        issn_list = parse_scimago_issns(row.get("issn", ""))

        # Remove any ISSNs that already appear in main output
        issn_list = [x for x in issn_list if x not in main_issn_set]
        if not issn_list:
            continue  # all ISSNs already present → skip

        discipline = re.sub(
            r"\(Q\d+\)",
            "",
            str(row.get("categories", "")).strip()
        ).strip()

        base = {
            "title": row.get("title", ""),
            "issn": ";".join(issn_list),            # e.g. "1234-5678;8765-4321"
            "publisher": row.get("publisher", ""),
            "ranking": row.get("sjr best quartile", ""),
            "discipline": discipline,
            "journalHome": ""
        }

        oa_val = str(row.get("open access diamond", "")).strip().lower()
        q_val = str(row.get("sjr best quartile", "")).strip().upper()

        if oa_val == "yes":
            r = base.copy()
            r["status"] = "Diamond"
            oa_rows.append(r)

        if q_val == "Q1":
            r = base.copy()
            r["status"] = "Diamond"
            q1_rows.append(r)

    cols = output_df.columns  # ensure same column order

    if oa_rows:
        oa_df = pd.DataFrame(oa_rows, columns=cols)
    else:
        oa_df = pd.DataFrame(columns=cols)

    if q1_rows:
        q1_df = pd.DataFrame(q1_rows, columns=cols)
    else:
        q1_df = pd.DataFrame(columns=cols)

    # Filter OA/Q1 extras so only ranking = Q1 is kept
    if not oa_df.empty:
        oa_df = oa_df[oa_df["ranking"].astype(str).str.upper() == "Q1"]

    if not q1_df.empty:
        q1_df = q1_df[q1_df["ranking"].astype(str).str.upper() == "Q1"]

    # Append OA Diamond and Q1 rows after main output
    final_output = pd.concat([output_df, oa_df, q1_df], ignore_index=True)

    # ---------- Use OpenAlex to fill missing journalHome (non-destructive) ----------
    try:
        lookup = OpenAlexLookup()
        filled_count = 0
        total_missing = 0

        for idx, row in final_output.iterrows():
            current_home = row.get("journalHome", "")

            # Skip if we already have a URL from CAUL / CSV3 logic
            if not is_empty(current_home):
                continue

            total_missing += 1
            issn_field = row.get("issn", "")
            issns = split_issns(issn_field)

            if not issns:
                # nothing to search with
                continue

            homepage = None
            # try each ISSN until we find one
            for issn in issns:
                homepage = lookup.lookup_homepage(issn)
                if homepage:
                    break

            if homepage:
                final_output.at[idx, "journalHome"] = homepage
                filled_count += 1
                print(f"[OpenAlex {filled_count}] Filled row {idx} ({row.get('title', 'No title')}): {homepage}")
            else:
                print(f"[OpenAlex MISS] Could not find homepage for row {idx} ISSNs={issns}")

        print(f"\n[OpenAlex] Total rows that were missing a homepage: {total_missing}")
        print(f"[OpenAlex] Rows successfully filled via OpenAlex: {filled_count}")
    except Exception as e:
        # If anything goes wrong, we still keep the original behaviour.
        print(f"[OpenAlex WARN] Skipping OpenAlex lookup due to error: {e}")

    # ---------- Save final CSV ----------
    final_output.to_csv(output_path, index=False, encoding="utf-8-sig")


# ----------------- GUI: Loading popup -----------------

class LoadingPopup:
    def __init__(self, parent):
        self.top = tk.Toplevel(parent)
        self.top.title("Processing...")
        self.top.geometry("300x120")
        self.top.resizable(False, False)
        self.top.grab_set()  # Make popup modal

        ttk.Label(self.top, text="Processing...\nPlease wait.", font=("Arial", 11)).pack(pady=15)

        self.progress = ttk.Progressbar(self.top, mode="indeterminate", length=250)
        self.progress.pack(pady=5)
        self.progress.start(10)  # animation speed

        # Center the popup on screen
        parent.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() // 2 - 150)
        y = parent.winfo_rooty() + (parent.winfo_height() // 2 - 60)
        self.top.geometry(f"+{x}+{y}")

    def close(self):
        self.progress.stop()
        self.top.destroy()


# ----------------- GUI: Main App -----------------

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("📊 ISSN Merger Tool")
        self.geometry("820x360")
        self.resizable(True, True)

        pad = {"padx": 10, "pady": 5}

        # CSV 1
        ttk.Label(self, text="CSV 1 (CAUL Data csv file):").grid(row=0, column=0, sticky="w", **pad)
        self.csv1_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.csv1_var, width=70).grid(row=0, column=1, **pad)
        ttk.Button(self, text="Browse", command=self.pick_csv1).grid(row=0, column=2, **pad)

        # CSV 2
        ttk.Label(self, text="CSV 2 (SCIMAGO Data csv file):").grid(row=1, column=0, sticky="w", **pad)
        self.csv2_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.csv2_var, width=70).grid(row=1, column=1, **pad)
        ttk.Button(self, text="Browse", command=self.pick_csv2).grid(row=1, column=2, **pad)

        # CSV 3
        ttk.Label(self, text="CSV 3 (Journal Website csv file):").grid(row=2, column=0, sticky="w", **pad)
        self.csv3_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.csv3_var, width=70).grid(row=2, column=1, **pad)
        ttk.Button(self, text="Browse", command=self.pick_csv3).grid(row=2, column=2, **pad)

        # Output
        ttk.Label(self, text="Output CSV file:").grid(row=3, column=0, sticky="w", **pad)
        self.out_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.out_var, width=70).grid(row=3, column=1, **pad)
        ttk.Button(self, text="Save As", command=self.pick_output).grid(row=3, column=2, **pad)

        # Run button
        ttk.Button(self, text="Run", command=self.run).grid(row=4, column=1, sticky="e", **pad)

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

    def run(self):
        csv1 = self.csv1_var.get()
        csv2 = self.csv2_var.get()
        csv3 = self.csv3_var.get()
        out = self.out_var.get()

        if not csv1 or not csv2:
            messagebox.showerror("Missing file", "Please select both CSV 1 (CAUL) and CSV 2 (SCIMAGO).")
            return
        if not out:
            messagebox.showerror("Missing output", "Please choose an output CSV file.")
            return

        # Show loading popup
        loading = LoadingPopup(self)

        # Run processing in a background thread so GUI stays responsive
        thread = threading.Thread(
            target=self._run_processing,
            args=(csv1, csv2, csv3, out, loading),
            daemon=True
        )
        thread.start()

    def _run_processing(self, csv1, csv2, csv3, out, loading):
        try:
            process_csv_files(csv1, csv2, csv3, out)
            # All UI updates must happen in main thread
            self.after(0, lambda: self._on_success(loading, out))
        except Exception as e:
            self.after(0, lambda: self._on_error(loading, e))

    def _on_success(self, loading, out):
        loading.close()
        messagebox.showinfo("Success", f"Processing complete!\n\nOutput saved to:\n{out}")

    def _on_error(self, loading, error):
        loading.close()
        messagebox.showerror("Error", str(error))


if __name__ == "__main__":
    App().mainloop()
