import pandas as pd

# Load the Excel file
file_path = "Book1.xlsx"  # Replace this with your actual file name
df = pd.read_excel(file_path)

# Print all column names so you can confirm
print("Available columns:", df.columns.tolist())

# Replace these with actual column names from your Excel file
col1_name = "ISSN1"  # ← e.g., 'ISSN'
col2_name = "ISSN2"  # ← e.g., 'Matched ISSN'

try:
    # Drop blanks, convert to string, strip whitespace
    col1_values = df[col1_name].dropna().astype(str).str.strip()
    col2_values = df[col2_name].dropna().astype(str).str.strip()

    # Compare: find values in Column1 that are NOT in Column2
    missing_in_col2 = col1_values[~col1_values.isin(col2_values)].unique()

    # Output results
    print(f"\nValues in '{col1_name}' that are missing from '{col2_name}':")
    if len(missing_in_col2) == 0:
        print(" No missing values. All values from Column1 are found in Column2.")
    else:
        for val in missing_in_col2:
            print(val)

except KeyError as e:
    print(f"\n Error: Column not found - {e}")
    print("Please check and update the column names listed above.")
