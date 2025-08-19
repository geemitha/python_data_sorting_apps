import psycopg2
from openpyxl import Workbook
import math

# === CONFIGURATION ===
DB_CONFIG = {
    'dbname': 'xxx',
    'user': 'xxx',
    'password': 'xxx',
    'host': 'xxx',
    'port': 'xxx'
}

SQL_QUERY = r"""SELECT 
    SUBSTRING(vf.field_content FROM '\d{9,12}[X]?|\d{13}') AS data_collection
FROM
    sierra_view.bib_view bv
JOIN
    sierra_view.varfield_view vf ON bv.id = vf.record_id
WHERE
    vf.marc_tag = '020' AND
    vf.field_content NOT LIKE '|z%' 
ORDER BY
    bv.title;"""  # Query to fetch bibliographic records with ISBN data
ROWS_PER_SHEET = 50000  # Change this number if needed
OUTPUT_FILE = 'output.xlsx'


# === FUNCTION TO FETCH DATA FROM POSTGRES ===
def fetch_data():
    try:
        print("Attempting to connect to database...")
        conn = psycopg2.connect(**DB_CONFIG)
        print("✓ Database connection successful!")
        
        cur = conn.cursor()
        cur.execute("SET statement_timeout = 1000000;")  # Set timeout to 10 minutes
        print("Executing SQL query...")

        cur.execute(SQL_QUERY)
        column_names = [desc[0] for desc in cur.description]
        data = cur.fetchall()
        print(f"Query executed successfully! Fetched {len(data)} rows.")
        
        cur.close()
        conn.close()
        print("Database connection closed.")
        return column_names, data
    except psycopg2.Error as e:
        print(f"Database error: {e}")
        raise
    except Exception as e:
        print(f"Unexpected error: {e}")
        raise


# === FUNCTION TO WRITE DATA TO EXCEL ===
def write_to_excel(headers, data):
    wb = Workbook()
    total_rows = len(data)
    sheet_count = math.ceil(total_rows / ROWS_PER_SHEET)

    for i in range(sheet_count):
        sheet_data = data[i * ROWS_PER_SHEET:(i + 1) * ROWS_PER_SHEET]
        sheet_name = f"Sheet{i + 1}"

        if i == 0:
            ws = wb.active
            ws.title = sheet_name
        else:
            ws = wb.create_sheet(title=sheet_name)

        ws.append(headers)  # Write column headers
        for row in sheet_data:
            ws.append(row)

    wb.save(OUTPUT_FILE)
    print(f"Data written to {OUTPUT_FILE} with {sheet_count} sheet(s).")


# === MAIN SCRIPT ===
if __name__ == '__main__':
    headers, data = fetch_data()
    write_to_excel(headers, data)
