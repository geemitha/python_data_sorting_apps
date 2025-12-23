import csv

input_file = "scimagojr 2024 (3) - Copy.csv"
output_file = "scimagojr_2024_cleaned.csv"

def convert_delimiter():
    # Open input with semicolon delimiter
    with open(input_file, "r", encoding="utf-8", newline="") as infile, \
         open(output_file, "w", encoding="utf-8", newline="") as outfile:

        reader = csv.reader(infile, delimiter=';')
        writer = csv.writer(outfile, delimiter=',')

        for row in reader:
            writer.writerow(row)

    print("Delimiter conversion completed!")
    print(f"Input : {input_file}")
    print(f"Output: {output_file}")


if __name__ == "__main__":
    convert_delimiter()
