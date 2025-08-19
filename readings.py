import pandas as pd
import re

# Load both CSVs
csv1 = pd.read_csv('utilisation.csv')
csv2 = pd.read_csv('audit.csv')

# Initialize lookup dictionaries
unit_name_map = {}
unit_full_map = {}

# Parse each row in csv1['unit']
for entry in csv1['unit']:
    entry = str(entry).strip()

    # Format 1: ECE6008: (ECE6008) Inclusive Practice in Education
    match1 = re.match(r'^([A-Z]+\d+):\s*\([A-Z]+\d+\)\s*(.*)', entry)

    # Format 2: RBF3210: RBF3210 ENVIRONMENTAL REHABILITATION (5) (4Week Block)
    match2 = re.match(r'^([A-Z]+\d+):\s*[A-Z]+\d+\s+(.*)', entry)

    if match1:
        code = match1.group(1)
        name = match1.group(2).strip()
        unit_name_map[code] = name
        unit_full_map[code] = entry

    elif match2:
        code = match2.group(1)
        name_raw = match2.group(2).strip()
        name = re.split(r'\s*\(', name_raw)[0].strip()
        unit_name_map[code] = name
        unit_full_map[code] = entry

# Function to clean ISBN/ISSN or URL column
def clean_isbn_issn_url(value):
    if pd.isna(value):
        return value
    
    value = str(value).strip()
    
    # Remove DK values
    value = re.sub(r'\bDK\b', '', value, flags=re.IGNORECASE)
    
    # Remove ISSN patterns (e.g., "ISSN: 1234-5678" or "1234-5678")
    value = re.sub(r'ISSN:?\s*\d{4}-\d{4}', '', value, flags=re.IGNORECASE)
    value = re.sub(r'\b\d{4}-\d{4}\b', '', value)
    
    # Remove URLs (http/https)
    value = re.sub(r'https?://[^\s]+', '', value, flags=re.IGNORECASE)
    
    # Clean up extra whitespace and separators
    value = re.sub(r'[,;]\s*$', '', value)  # Remove trailing commas/semicolons
    value = re.sub(r'^\s*[,;]\s*', '', value)  # Remove leading commas/semicolons
    value = re.sub(r'\s+', ' ', value)  # Replace multiple spaces with single space
    value = value.strip()
    
    return value if value else ''

# Clean the ISBN/ISSN or URL column
if 'ISBN/ISSN or URL' in csv2.columns:
    csv2['ISBN/ISSN or URL'] = csv2['ISBN/ISSN or URL'].apply(clean_isbn_issn_url)

# Add both new columns to csv2
csv2['unit name'] = csv2['unit'].map(unit_name_map)
csv2['full name'] = csv2['unit'].map(unit_full_map)

# Select only the required columns
columns_to_keep = [
    'ISBN/ISSN or URL',
    'Publication Title',
    'Publisher Name', 
    'Date of Publication',
    'Department name',
    'unit name',
    'unit',
    'Start of Communication'
    
]

# Filter columns that actually exist in the dataframe
existing_columns = [col for col in columns_to_keep if col in csv2.columns]

# Create filtered dataframe with only the required columns
csv2_filtered = csv2[existing_columns]

# Rename columns if needed
column_rename_map = {
    'ISBN/ISSN or URL': 'ISBN',
    'Publication Title': 'Resource Title',
    'Publisher Name': 'Publisher',
    'Department name': 'School Name',
    'Date of Publication': 'Edition',
    'unit name': 'Unit Name',
    'unit': 'Unit Code',
    'Start of Communication': 'Year'
    
}

# Apply renaming only for columns that exist
csv2_filtered = csv2_filtered.rename(columns=column_rename_map)

# Save result with only the specified columns
csv2_filtered.to_csv('output_new.csv', index=False)
print("Done! File saved as output_new.csv")
print(f"Columns included: {list(csv2_filtered.columns)}")
