import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pandas as pd
import re
import os

# ---- Helper functions ----
def safe_read_csv(path, sep=","):
    """Try UTF-8 first, then fall back to Latin-1 if needed."""
    try:
        return pd.read_csv(path, sep=sep, encoding="utf-8")
    except UnicodeDecodeError:
        return pd.read_csv(path, sep=sep, encoding="latin1")

def format_issn(issn):
    if pd.isna(issn):
        return ''
    issn = str(issn)
    # remove invisible / weird spaces
    issn = re.sub(r'[\s\u200B\u200C\u200D\uFEFF]', '', issn)
    # normalize dash characters
    issn = re.sub(r'[\u2010-\u2015\u2212]', '-', issn)
    # remove any remaining dashes then reinsert
    issn = issn.replace('-', '')
    return f"{issn[:4]}-{issn[4:]}" if len(issn) == 8 else ''

def first_non_empty(series):
    """Return the first non-empty, non-NaN string from a Series, or ''."""
    s = series.dropna().astype(str)
    s = s[s.str.strip() != '']
    return s.iloc[0] if not s.empty else ''

def join_unique_issns(series):
    """Join unique, non-empty ISSNs into 'ISSN1;ISSN2' format."""
    vals = [v.strip() for v in series.astype(str)
            if v and str(v).strip() and str(v).strip().lower() != 'nan']
    unique = sorted(set(vals))
    return ';'.join(unique)

def process_csv_files(csv1_path, csv2_path, csv3_path, output_path):
    # ---------- CSV 1 (CAUL) ----------
    df1 = safe_read_csv(csv1_path)
    df1.columns = df1.columns.str.strip().str.lower()

    required1 = {'issn', 'eissn', 'victoria university'}
    if not required1.issubset(df1.columns):
        raise ValueError("CSV 1 must contain: 'ISSN', 'eISSN', 'Victoria University'.")

    # Keep only rows where Victoria University = Y
    df1 = df1[df1['victoria university'].astype(str).str.strip().str.lower() == 'y']

    # Normalise print & e-ISSN
    df1['issn'] = df1['issn'].apply(format_issn)
    df1['eissn'] = df1['eissn'].apply(format_issn)

    # Stable ID for each CAUL journal for grouping later
    df1 = df1.reset_index(drop=True)
    df1['journal_id'] = df1.index

    # Expand ISSNs for matching (print and eISSN) – does NOT create duplicates in final output
    base_rows = df1.copy()
    base_rows['issn_for_merge'] = base_rows['issn']

    eissn_rows = df1[df1['eissn'] != ''].copy()
    eissn_rows['issn_for_merge'] = eissn_rows['eissn']

    df1_extended = pd.concat([base_rows, eissn_rows], ignore_index=True)
    df1_extended = df1_extended[
        df1_extended['issn_for_merge'].astype(str).str.strip() != ''
    ]

    # ---------- CSV 2 (SCIMAGO) ----------
    df2 = safe_read_csv(csv2_path, sep=';')
    df2.columns = df2.columns.str.strip().str.lower()
    if 'issn' not in df2.columns:
        raise ValueError("CSV 2 must contain 'ISSN'.")

    # Explode SCIMAGO ISSN into one ISSN per row for merging
    exploded_rows = []
    for _, row in df2.iterrows():
        raw_issns = str(row['issn']).split(',')
        formatted_issns = [format_issn(issn) for issn in raw_issns if format_issn(issn)]
        for issn in formatted_issns:
            exploded_rows.append({
                'scimago_issn': issn,
                'sjr best quartile': row.get('sjr best quartile', ''),
                'categories': re.sub(
                    r'\(Q\d+\)',
                    '',
                    str(row.get('categories', '')).strip()
                ).strip(),
                'open access diamond': row.get('open access diamond', ''),
                'scimago_title': row.get('title', ''),
                'scimago_publisher': row.get('publisher', '')
            })
    df2_expanded = pd.DataFrame(exploded_rows)

    # Merge CAUL with SCIMAGO on ISSN (using issn_for_merge)
    merged = pd.merge(
        df1_extended,
        df2_expanded,
        left_on='issn_for_merge',
        right_on='scimago_issn',
        how='left'
    )

    # ---------- CSV 3 (Journal Website) ----------
    if csv3_path:
        df3 = safe_read_csv(csv3_path)
        df3.columns = df3.columns.str.strip().str.lower()
        if not {'issn', 'journal website'}.issubset(df3.columns):
            raise ValueError("CSV 3 must contain 'ISSN' and 'Journal Website'.")
        df3['issn'] = df3['issn'].apply(format_issn)
        df3 = df3.rename(columns={'issn': 'website_issn'})

        merged = pd.merge(
            merged,
            df3[['website_issn', 'journal website']],
            left_on='issn_for_merge',
            right_on='website_issn',
            how='left',
            suffixes=('', '_csv3')
        )

    # ---------- Collapse to one row per journal_id ----------
    group_cols = {
        'journal name': 'first',
        'publisher name': 'first',
        'issn': 'first',
        'eissn': 'first',
        'sjr best quartile': first_non_empty,
        'categories': first_non_empty,
        'journal website': first_non_empty,
    }

    if 'journal website_csv3' in merged.columns:
        group_cols['journal website_csv3'] = first_non_empty

    # Collect all ISSNs used for merging (print + eISSN)
    group_cols['issn_for_merge'] = join_unique_issns

    grouped = merged.groupby('journal_id').agg(group_cols).reset_index(drop=True)

    # Build final ISSN column as "ISSN1;ISSN2"
    def combine_issns(row):
        parts = []
        for col in ['issn', 'eissn', 'issn_for_merge']:
            val = str(row.get(col, '')).strip()
            if val and val.lower() != 'nan':
                for piece in val.split(';'):
                    piece = piece.strip()
                    if piece and piece not in parts:
                        parts.append(piece)
        return ';'.join(parts)

    grouped['issn_combined'] = grouped.apply(combine_issns, axis=1)

    # Decide final journalHome (prefer CAUL, then CSV3)
    if 'journal website_csv3' in grouped.columns:
        grouped['journalHome'] = grouped.apply(
            lambda r: first_non_empty(
                pd.Series([r.get('journal website', ''), r.get('journal website_csv3', '')])
            ),
            axis=1
        )
    else:
        grouped['journalHome'] = grouped['journal website'].apply(
            lambda x: first_non_empty(pd.Series([x]))
        )

    # Main output (CAUL + SCIMAGO merged)
    output_df = grouped[[
        'journal name',
        'issn_combined',
        'publisher name',
        'sjr best quartile',
        'categories',
        'journalHome'
    ]].rename(columns={
        'journal name': 'title',
        'issn_combined': 'issn',
        'publisher name': 'publisher',
        'sjr best quartile': 'ranking',
        'categories': 'discipline'
    })

    # ---------- Collect ISSNs already present in main output ----------
    main_issn_set = set()
    for issn_str in output_df['issn'].astype(str):
        if not issn_str or issn_str.lower() == 'nan':
            continue
        for part in str(issn_str).split(';'):
            part = part.strip()
            if part:
                main_issn_set.add(part)

    final_output = output_df

    # ---------- Extra SCIMAGO-only outputs: Open Access Diamond = Yes & Q1 ----------
    def parse_scimago_issns(raw):
        """Parse a SCIMAGO ISSN field into a list of formatted ISSNs."""
        issns = []
        for part in str(raw).split(','):
            f = format_issn(part)
            if f:
                issns.append(f)
        # unique, keep order
        seen = set()
        ordered = []
        for x in issns:
            if x not in seen:
                seen.add(x)
                ordered.append(x)
        return ordered

    if 'open access diamond' in df2.columns:
        oa_rows = []
        q1_rows = []

        for _, row in df2.iterrows():
            issn_list = parse_scimago_issns(row.get('issn', ''))

            # Remove ISSNs already in main output
            issn_list = [x for x in issn_list if x not in main_issn_set]
            if not issn_list:
                # all ISSNs already present in main output → skip this journal
                continue

            # Clean categories (remove "(Q1)" etc.)
            discipline = re.sub(
                r'\(Q\d+\)',
                '',
                str(row.get('categories', '')).strip()
            ).strip()

            base_row = {
                'title': row.get('title', ''),
                'issn': ';'.join(issn_list),   # e.g. "1234-5678;8765-4321"
                'publisher': row.get('publisher', ''),
                'ranking': row.get('sjr best quartile', ''),
                'discipline': discipline,
                'journalHome': '',             # no website from SCIMAGO
            }

            oa_val = str(row.get('open access diamond', '')).strip().lower()
            q_val = str(row.get('sjr best quartile', '')).strip().upper()

            if oa_val == 'yes':
                oa_rows.append(base_row)

            if q_val == 'Q1':
                q1_rows.append(base_row)

        # Convert to DataFrames with same columns as main output
        oa_output = (
            pd.DataFrame(oa_rows, columns=final_output.columns)
            if oa_rows else
            pd.DataFrame(columns=final_output.columns)
        )
        q1_output = (
            pd.DataFrame(q1_rows, columns=final_output.columns)
            if q1_rows else
            pd.DataFrame(columns=final_output.columns)
        )

        # Append OA and Q1 Scimago-only rows after main output
        final_output = pd.concat([final_output, oa_output, q1_output], ignore_index=True)

    # ---------- Save final CSV ----------
    final_output.to_csv(output_path, index=False, encoding="utf-8-sig")


# ---- GUI ----
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("📊 ISSN Merger Tool")
        self.geometry("800x350")
        self.configure(bg="#f4f4f4")
        self.resizable(True, True)

        style = ttk.Style(self)
        style.configure("TButton", font=("Segoe UI", 10), padding=6)
        style.configure("TLabel", background="#f4f4f4", font=("Segoe UI", 10))

        pad = {'padx': 10, 'pady': 5}

        # CSV 1
        ttk.Label(self, text="CSV 1 (CAUL Data csv file):").grid(row=0, column=0, sticky="w", **pad)
        self.csv1_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.csv1_var, width=70).grid(row=0, column=1, **pad)
        ttk.Button(self, text="📂 Browse", command=self.pick_csv1).grid(row=0, column=2, **pad)

        # CSV 2
        ttk.Label(self, text="CSV 2 (Scimago Data csv file):").grid(row=1, column=0, sticky="w", **pad)
        self.csv2_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.csv2_var, width=70).grid(row=1, column=1, **pad)
        ttk.Button(self, text="📂 Browse", command=self.pick_csv2).grid(row=1, column=2, **pad)

        # CSV 3
        ttk.Label(self, text="CSV 3 (Journal Website csv file):").grid(row=2, column=0, sticky="w", **pad)
        self.csv3_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.csv3_var, width=70).grid(row=2, column=1, **pad)
        ttk.Button(self, text="📂 Browse", command=self.pick_csv3).grid(row=2, column=2, **pad)

        # Output
        ttk.Label(self, text="Output file:").grid(row=3, column=0, sticky="w", **pad)
        self.out_var = tk.StringVar()
        ttk.Entry(self, textvariable=self.out_var, width=70).grid(row=3, column=1, **pad)
        ttk.Button(self, text="💾 Save as", command=self.pick_output).grid(row=3, column=2, **pad)

        # Run Button
        self.run_btn = ttk.Button(self, text="🚀 Start Processing", command=self.run)
        self.run_btn.grid(row=4, column=1, sticky="e", **pad)

        # Status
        self.status = ttk.Label(self, text="", foreground="green")
        self.status.grid(row=5, column=1, sticky="w", **pad)

    def pick_csv1(self):
        p = filedialog.askopenfilename(title="Select CSV 1", filetypes=[("CSV files", "*.csv")])
        if p:
            self.csv1_var.set(p)

    def pick_csv2(self):
        p = filedialog.askopenfilename(title="Select CSV 2", filetypes=[("CSV files", "*.csv")])
        if p:
            self.csv2_var.set(p)

    def pick_csv3(self):
        p = filedialog.askopenfilename(title="Select CSV 3", filetypes=[("CSV files", "*.csv")])
        if p:
            self.csv3_var.set(p)

    def pick_output(self):
        default = "merged_output.csv"
        start_dir = os.path.dirname(self.csv1_var.get()) or os.getcwd()
        p = filedialog.asksaveasfilename(
            title="Save output CSV",
            defaultextension=".csv",
            initialdir=start_dir,
            initialfile=default,
            filetypes=[("CSV files", "*.csv")]
        )
        if p:
            self.out_var.set(p)

    def run(self):
        csv1 = self.csv1_var.get()
        csv2 = self.csv2_var.get()
        csv3 = self.csv3_var.get()
        out = self.out_var.get()

        if not csv1 or not csv2:
            messagebox.showerror("Missing file", "Please select both CSV 1 and CSV 2.")
            return
        if not out:
            messagebox.showerror("Missing output", "Please choose an output file.")
            return

        try:
            self.run_btn.config(state="disabled")
            self.status.config(text="Processing… please wait.")
            self.update_idletasks()

            process_csv_files(csv1, csv2, csv3, out)

            self.status.config(text=f"✅ Done! Output saved to:\n{out}")
            messagebox.showinfo("Success", f"Output saved to:\n{out}")
        except Exception as e:
            self.status.config(text="")
            messagebox.showerror("Error", str(e))
        finally:
            self.run_btn.config(state="normal")


if __name__ == "__main__":
    App().mainloop()
