import pandas as pd
from collections import defaultdict

# Load Excel file
input_file = "students_prod_ad_21012025ORef.xlsx"  # change this to your actual file name
df = pd.read_excel(input_file)



entry_counts = defaultdict(int)
entry_metadata = defaultdict(set)

# Process each row
for _, row in df.iterrows():
    metadata = str(row[0]).strip()  # From column A
    entries = str(row[1]).split('|')  # From column B

    for entry in entries:
        clean_entry = entry.strip()
        if clean_entry:
            entry_counts[clean_entry] += 1
            entry_metadata[clean_entry].add(metadata)

# Build output DataFrame
output_data = []

for entry, count in entry_counts.items():
    metadata_joined = " | ".join(sorted(entry_metadata[entry]))
    output_data.append([entry, count, metadata_joined])

output_df = pd.DataFrame(output_data, columns=[
    "Unit ID", "Duplicate Count", "Associated Student Data"
])

# Save to Excel
output_df.to_excel("output_summary.xlsx", index=False)
print("Summary written to output_summary.xlsx")