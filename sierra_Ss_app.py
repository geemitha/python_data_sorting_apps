import tkinter as tk
from tkinter import messagebox, filedialog
import pandas as pd
import psycopg2

# ---------------- SQL QUERY ----------------
SQL_QUERY = """SELECT 
    'Field Type: Number, Database ID' AS "ID (Required)",
    
    'Field Type: Input Text' || CHR(10) ||
    'Field Info: Char.Limit is 255. HTML not allowed.' || CHR(10) ||
    'e.g. Academic OneFile' AS "DATABASE NAME (Required)",
    
    'Field Type: Radio Group' || CHR(10) ||
    'Field Info: If Blank, "Show" will be applied.' || CHR(10) ||
    'Field Values: Show, Hide' || CHR(10) ||
    'e.g. Show' AS "PUBLIC DATABASE DISPLAY",
    
    'Field Type: Radio Group' || CHR(10) ||
    'Field Info: If Blank: "Active" will be applied.' || CHR(10) ||
    'Field Values: Active, Inactive' || CHR(10) ||
    'e.g. Inactive' AS "DATABASE LANDING PAGE",
    
    'Field Type: URL' || CHR(10) ||
    'Field Info: Full URL format (https://…)' || CHR(10) ||
    'e.g. https://ebsco.com/academicOnefile' AS "DATABASE URL",
    
    'Field Type: Radio Group' || CHR(10) ||
    'Field Info: If Blank, "No" will be applied.' || CHR(10) ||
    'Field Values: Yes, No' || CHR(10) ||
    'e.g. No' AS "USE PROXY?",
    
    'Field Type: Input Text' || CHR(10) ||
    'Field Info: Char.Limit is 100' || CHR(10) ||
    'e.g. adacemi-one-file' AS "FRIENDLY URL",
    
    'Field Type: Input Text' || CHR(10) ||
    'Field Info: Char.Limit is 500. If Blank, the landing page URL will be auto-generated based on the database name' AS "DATABASE LANDING PAGE FRIENDLY URL",
    
    'Field Type: Text Area' || CHR(10) ||
    'Field Info: Values delimited with semi-colon.' || CHR(10) ||
    'e.g. Alt Name 1; Alt Name 2' AS "ALTERNATE NAMES",
    
    'Field Type: Text Area' || CHR(10) ||
    'Field Info: Values delimited with semi-colon.' || CHR(10) ||
    'e.g. Keyword 1; Keyword 2' AS "KEYWORDS & MISSPELLINGS",
    
    'Field Type: Rich Text' || CHR(10) ||
    'Field Info: Char.Limit is 5000. Basic HTML allowed.' || CHR(10) ||
    'e.g. This is the db description' AS "DATABASE DESCRIPTION",
    
    'Field Type: Single Select' || CHR(10) ||
    'Field Info: Vendor must exist in the system.' || CHR(10) ||
    'e.g. EBSCO' AS "VENDOR",
    
    'Field Type: Multi Select' || CHR(10) ||
    'Field Info: Type must exist in the system. Values delimited with semi-colon.' || CHR(10) ||
    'e.g. Abstracts; Article; Data' AS "TYPES",
    
    'Field Type: Multi Select' || CHR(10) ||
    'Field Info: Subjects must exist in the system. Values delimited with semi-colon.' || CHR(10) ||
    'Field Values: subjects available in the system.' || CHR(10) ||
    'e.g. Science; Economics' AS "ASSOCIATED SUBJECTS",
    
    'Field Type: Multi Select' || CHR(10) ||
    'Field Info: Subjects added must exist in the system. Values delimited with semi-colon.' || CHR(10) ||
    'Field Values: any of the subjects added to the Associated Subjects column.' || CHR(10) ||
    'e.g. Science; Economics' AS "BEST BETS",
    
    'Field Type: Checkbox' || CHR(10) ||
    'Field Info: If left Blank, none will be applied.' || CHR(10) ||
    'Values: New, Trial, Featured.' || CHR(10) ||
    'e.g. New; Trial' AS "ATTRIBUTES",
    
    'Field Type: Multi Select' || CHR(10) ||
    'Field Info: If left Blank, none will be applied.' || CHR(10) ||
    'Values: flags name in Metadata - Flags section' || CHR(10) ||
    'e.g. Restricted; Test' AS "FLAGS",
    
    'Field Type: URL' || CHR(10) ||
    'Field Info: Full URL format (https://…)' || CHR(10) ||
    'e.g. Https://libraryicons' AS "THUMBNAIL URL",
    
    'Field Type: Input Text' || CHR(10) ||
    'Field Info: Char. Limit is 100' || CHR(10) ||
    'e.g. EBSCO_Logo' AS "THUMBNAIL ALT TEXT",
    
    'Field Type: Rich Text' || CHR(10) ||
    'Field Info: Char.Limit is 5000. Basic HTML allowed.' || CHR(10) ||
    'e.g. Providing extra info about the db.' AS "MORE INFO",
    
    'Field Type: Rich Text' || CHR(10) ||
    'Field Info: Char.Limit is 5000. Basic HTML allowed.' || CHR(10) ||
    'e.g. Adding a review to this…' AS "LIBRARIAN REVIEW",
    
    'Field Type: Link' || CHR(10) ||
    'Field Info: Char.Limit is 255 for link and 255 for URL. HTML not allowed. Name and URL delimited with semi-colon' || CHR(10) ||
    'e.g. LinkName;https://linkurl.com' AS "APP AVAILABLE (CUSTOM FIELD)",
    
    'Field Type: Link' || CHR(10) ||
    'Field Info: Char.Limit is 255 for link and 255 for URL. HTML not allowed. Name and URL delimited with semi-colon' || CHR(10) ||
    'e.g. LinkName;https://linkurl.com' AS "DATABASE HELP (CUSTOM FIELD)",
    
    'Field Type: Text Area' || CHR(10) ||
    'Field Info: Char. Limit is 1000' AS "INTERNAL NOTE",
    
    'Field Type: Multi Select' || CHR(10) ||
    'Field Info: Access Mode must exist in the system. Values delimited with semi-colon.' || CHR(10) ||
    'e.g. Public; No Restricted' AS "ACCESS MODES",
    
    'Field Type: Single Select' || CHR(10) ||
    'Field Info: Account must exist or will be assigned automatically.' || CHR(10) ||
    'Values: Account ID or email address' AS "OWNER",
    
    'Field Type: Multi Select' || CHR(10) ||
    'Field Info: icons added must exist in the system. Values delimited with semi-colon.' || CHR(10) ||
    'Values: icon ID in Assets - Icons section' || CHR(10) ||
    'e.g. 5155; 7100; 1221' AS "RESOURCE ICONS",
    
    'Field Type: Multi Select' || CHR(10) ||
    'Field Info: Enter a pair of values. Pairs are delimited with a semi-colon.' || CHR(10) ||
    'Values:' || CHR(10) ||
    'e.g. ER: Yes; ILL: No' AS "PERMITTED USES"

UNION ALL

SELECT
    COALESCE(va.field_content, '') AS "ID (Required)",
    vt.field_content AS "DATABASE NAME (Required)",
    CASE 
        WHEN e.suppress_code = 'n' THEN 'Hide'
        WHEN e.suppress_code IS NULL OR e.suppress_code = '' THEN 'Show'
        ELSE 'Show' 
    END AS "PUBLIC DATABASE DISPLAY",
    'Inactive' AS "DATABASE LANDING PAGE",
    vy.field_content AS "DATABASE URL",
    'No' AS "USE PROXY?",
 	'' AS "FRIENDLY URL",
    '' AS "DATABASE LANDING PAGE FRIENDLY URL",
    COALESCE(key.alternate_names, '') AS "ALTERNATE NAMES",
    '' AS "KEYWORDS & MISSPELLINGS",
    COALESCE(ve.field_content, '') AS "DATABASE DESCRIPTION",
    COALESCE(cv.field_content, '') AS "VENDOR",
    COALESCE(types.types, '') AS "TYPES",
    COALESCE(sub.associated_subjects, '') AS "ASSOCIATED SUBJECTS",
    '' AS "BEST BETS",
	CASE 
        WHEN e.activation_gmt BETWEEN (CURRENT_DATE - INTERVAL '3 month') AND CURRENT_DATE THEN 'New' 
        ELSE '' 
    END ||
    CASE 
        WHEN e.resource_status_code = 't' THEN 'Trial'
        ELSE '' 
    END AS "ATTRIBUTES",
    '' AS "FLAGS",
    '' AS "THUMBNAIL URL",
    '' AS "THUMBNAIL ALT TEXT",
    '' AS "MORE INFO",
	'' AS "LIBRARIAN REVIEW",
    '' AS "APP AVAILABLE (CUSTOM FIELD)",
    '' AS "DATABASE HELP (CUSTOM FIELD)",
    '' AS "INTERNAL NOTE",
	COALESCE(access.Access_mode, '') AS "Access Mode",
	'' AS "OWNER",
    CASE
        WHEN e.rights_code = 'd' AND e.country_code != 'at' THEN '21787'
        WHEN e.country_code = 'at' AND e.rights_code != 'd' THEN '21788'
        WHEN e.rights_code = 'd' AND e.country_code = 'at' THEN '21787;21788'
        ELSE '' 
    END AS "RESOURCE ICONS",
    COALESCE(
        permitted.permitted_uses ||
        CASE 
            WHEN permitted.permitted_uses IS NOT NULL 
                 AND prohibited.prohibited_uses IS NOT NULL 
            THEN '; ' 
            ELSE '' 
        END ||
        prohibited.prohibited_uses, 
        ''
    ) AS "PERMITTED & PROHIBITED USES"

FROM 
    sierra_view.resource_view e
LEFT OUTER JOIN sierra_view.contact_view c ON c.code = e.access_provider_code
LEFT OUTER JOIN sierra_view.varfield_view AS cv ON c.id = cv.record_id AND cv.varfield_type_code = 't'
LEFT OUTER JOIN sierra_view.varfield_view AS vt ON e.id = vt.record_id AND vt.varfield_type_code = 't'
LEFT OUTER JOIN sierra_view.varfield_view AS vy ON e.id = vy.record_id AND vy.varfield_type_code = 'y'
LEFT OUTER JOIN sierra_view.varfield_view AS ve ON e.id = ve.record_id AND ve.varfield_type_code = 'e'
LEFT OUTER JOIN sierra_view.varfield_view AS va ON e.id = va.record_id AND va.varfield_type_code = 'a'
LEFT JOIN sierra_view.resource_record_license_record_link AS link ON e.id = link.resource_record_id
LEFT JOIN sierra_view.license_view AS l ON l.id = link.license_record_id
LEFT JOIN (
    SELECT l.id AS license_id, string_agg(perm.field_content || ':Permitted', '; ') AS permitted_uses
    FROM sierra_view.license_view l
    JOIN sierra_view.varfield_view AS perm ON l.id = perm.record_id AND perm.varfield_type_code = 't'
    GROUP BY l.id
) permitted ON permitted.license_id = l.id
LEFT JOIN (
    SELECT l.id AS license_id, string_agg(proh.field_content || ':Prohibited', '; ') AS prohibited_uses
    FROM sierra_view.license_view l
    JOIN sierra_view.varfield_view AS proh ON l.id = proh.record_id AND proh.varfield_type_code = 'v'
    GROUP BY l.id
) prohibited ON prohibited.license_id = l.id
LEFT JOIN (
    SELECT l.id AS license_id, string_agg(acc.field_content, '; ') AS Access_mode
    FROM sierra_view.license_view l
    JOIN sierra_view.varfield_view AS acc ON l.id = acc.record_id AND acc.varfield_type_code = 'u'
    GROUP BY l.id
) access ON access.license_id = l.id
LEFT OUTER JOIN (
    SELECT etypes.id, COALESCE(string_agg(vv.field_content, '; '), '') AS types
    FROM sierra_view.resource_view etypes
    JOIN sierra_view.varfield_view AS vv ON etypes.id = vv.record_id AND vv.varfield_type_code = 'v'
    GROUP BY etypes.id
) types ON e.id = types.id
LEFT OUTER JOIN (
    SELECT esub.id, COALESCE(string_agg(vd.field_content, '; '), '') AS associated_subjects
    FROM sierra_view.resource_view esub
    JOIN sierra_view.varfield_view AS vd ON esub.id = vd.record_id AND vd.varfield_type_code = 'd'
    GROUP BY esub.id
) sub ON e.id = sub.id
LEFT OUTER JOIN (
    SELECT ekey.id, COALESCE(string_agg(vx.field_content, '; '), '') AS alternate_names
    FROM sierra_view.resource_view ekey
    JOIN sierra_view.varfield_view AS vx ON ekey.id = vx.record_id AND vx.varfield_type_code = 'x'
    GROUP BY ekey.id
) key ON e.id = key.id
WHERE 
    (e.suppress_code != 'n') 
    AND (va.field_content IS NOT NULL AND va.field_content != '')
	AND (l.status_code) = 'c';
"""

# ---------------- Functions ----------------
def run_export():
    host = host_entry.get().strip()
    port = port_entry.get().strip()
    database = db_entry.get().strip()
    user = user_entry.get().strip()
    password = password_entry.get().strip()

    if not all([host, port, database, user, password]):
        messagebox.showwarning("Missing Info", "Please fill in all fields.")
        return

    OUTPUT_FILE = filedialog.asksaveasfilename(
        defaultextension=".xlsx",
        filetypes=[("Excel Files", "*.xlsx")],
        title="Save Excel File As"
    )
    if not OUTPUT_FILE:
        return

    try:
        print(f"Connecting to: {host}:{port}/{database} as {user}")
        messagebox.showinfo("Please wait", "Running query... This may take a few moments.")

        conn = psycopg2.connect(
            host=host,
            port=port,
            dbname=database,
            user=user,
            password=password
        )

        df = pd.read_sql_query(SQL_QUERY, conn)
        conn.close()

        print(f"Saving results to {OUTPUT_FILE} ...")
        df.to_excel(OUTPUT_FILE, index=False, sheet_name="Import Template")
        messagebox.showinfo("Success", f"Excel file saved successfully:\n{OUTPUT_FILE}")

    except Exception as e:
        messagebox.showerror("Error", f"❌ Something went wrong:\n\n{e}")


# ---------------- GUI Layout ----------------
root = tk.Tk()
root.title("Sierra → Excel Export Tool")
root.geometry("400x400")
root.resizable(False, False)

tk.Label(root, text="Database Export Configuration", font=("Segoe UI", 14, "bold")).pack(pady=10)

frame = tk.Frame(root)
frame.pack(pady=5)

tk.Label(frame, text="Host:").grid(row=0, column=0, sticky="e")
host_entry = tk.Entry(frame, width=30)
host_entry.insert(0, "216.147.221.141")
host_entry.grid(row=0, column=1)

tk.Label(frame, text="Port:").grid(row=1, column=0, sticky="e")
port_entry = tk.Entry(frame, width=30)
port_entry.insert(0, 1032)  # default PostgreSQL port
port_entry.grid(row=1, column=1)

tk.Label(frame, text="Database:").grid(row=2, column=0, sticky="e")
db_entry = tk.Entry(frame, width=30)
db_entry.insert(0, "iii")  # default database name
db_entry.grid(row=2, column=1)

tk.Label(frame, text="User:").grid(row=3, column=0, sticky="e")
user_entry = tk.Entry(frame, width=30)
user_entry.grid(row=3, column=1)

tk.Label(frame, text="Password:").grid(row=4, column=0, sticky="e")
password_entry = tk.Entry(frame, width=30, show="*")
password_entry.grid(row=4, column=1)

tk.Button(root, text="Generate Excel File", bg="#0078D7", fg="white",
          font=("Segoe UI", 11, "bold"), command=run_export).pack(pady=20)

root.mainloop()
