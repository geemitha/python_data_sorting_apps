import pandas as pd
import requests
import time
import math

# ==== CONFIGURE THESE ====
INPUT_CSV = "journals_input.csv"
OUTPUT_CSV = "journals_with_homepages.csv"
BASE_URL = "https://api.openalex.org/sources"

# polite delay between *new* ISSN API calls (seconds)
REQUEST_DELAY = 0.2


def is_empty(val):
    """Return True if a value is NaN or an empty string after stripping."""
    if val is None:
        return True
    if isinstance(val, float) and math.isnan(val):
        return True
    return str(val).strip() == ""


def clean_single_issn(raw):
    """
    Normalise one ISSN string:
    - strip spaces
    - replace weird hyphens with a normal hyphen
    - keep only patterns that look like dddd-dddd
    """
    if is_empty(raw):
        return None

    s = str(raw).strip()

    # Replace common weird dash characters with normal hyphen
    for bad_dash in ["–", "—", "-", "−", "Â–"]:
        s = s.replace(bad_dash, "-")

    # Sometimes people forget the hyphen; we *could* try to repair that,
    # but here we'll just trust it's already 4-4 with hyphen.
    if len(s) == 9 and s[4] == "-":
        return s
    # If it's 8 digits with no hyphen, you *could* auto-insert:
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
    Small helper with a cache so we only call OpenAlex once per ISSN.
    """

    def __init__(self, base_url=BASE_URL, delay=REQUEST_DELAY):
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
            print(f"[WARN] Request error for ISSN {issn}: {e}")
            self.cache[issn] = None
            return None

        if resp.status_code != 200:
            print(f"[WARN] Non-200 status for ISSN {issn}: {resp.status_code}")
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


def main():
    print(f"Loading input CSV: {INPUT_CSV}")
    df = pd.read_csv(INPUT_CSV)

    # Normalise column names just in case (strip spaces)
    df.columns = [c.strip() for c in df.columns]

    if "issn" not in df.columns or "journalHome" not in df.columns:
        raise ValueError("CSV must contain 'issn' and 'journalHome' columns.")

    lookup = OpenAlexLookup()

    # Track how many we fill
    filled_count = 0
    total_missing = 0

    for idx, row in df.iterrows():
        current_home = row["journalHome"]

        if not is_empty(current_home):
            # already has a URL, skip
            continue

        total_missing += 1
        issn_field = row["issn"]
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
            df.at[idx, "journalHome"] = homepage
            filled_count += 1
            print(f"[{filled_count}] Filled row {idx} ({row.get('title', 'No title')}): {homepage}")
        else:
            print(f"[MISS] Could not find homepage for row {idx} ISSNs={issns}")

    print(f"\nTotal rows that were missing a homepage: {total_missing}")
    print(f"Rows successfully filled via OpenAlex: {filled_count}")

    print(f"Saving output CSV to: {OUTPUT_CSV}")
    df.to_csv(OUTPUT_CSV, index=False)
    print("Done.")


if __name__ == "__main__":
    main()
