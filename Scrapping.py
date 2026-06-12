import requests
from bs4 import BeautifulSoup
import json
import csv
import time
from urllib.parse import urljoin

def get_user_input():
    url = input("URL: ").strip()
    if not url.startswith("http"):
        url = "https://" + url
    
    selectors = {}
    print("Enter CSS selectors (field_name = selector), blank line to finish:")
    while True:
        line = input("> ").strip()
        if not line:
            break
        if "=" in line:
            name, sel = line.split("=", 1)
            selectors[name.strip()] = sel.strip()
    
    fmt = input("Output format (json/csv): ").strip().lower() or "json"
    fname = input("Output filename: ").strip() or "data"
    return url, selectors, fmt, fname

def fetch(url):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    r = requests.get(url, headers=headers, timeout=30)
    r.raise_for_status()
    return r.text

def extract(html, selectors):
    soup = BeautifulSoup(html, "lxml")
    data = {}
    for field, selector in selectors.items():
        elems = soup.select(selector)
        if elems:
            # Check for ::attr() syntax
            if "::attr(" in selector:
                attr = selector.split("::attr(")[-1].rstrip(")")
                clean_sel = selector.split("::attr(")[0]
                elems = soup.select(clean_sel)
                data[field] = [e.get(attr) for e in elems if e.get(attr)]
            else:
                data[field] = [e.get_text(strip=True) for e in elems]
        else:
            data[field] = []
    return data

def save(data, fmt, fname):
    if fmt == "json":
        with open(f"{fname}.json", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    elif fmt == "csv":
        # Flatten lists for CSV
        max_len = max(len(v) for v in data.values()) if data else 0
        rows = []
        for i in range(max_len):
            row = {k: (v[i] if i < len(v) else "") for k, v in data.items()}
            rows.append(row)
        with open(f"{fname}.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=data.keys())
            writer.writeheader()
            writer.writerows(rows)
    print(f"Saved to {fname}.{fmt}")

def main():
    url, selectors, fmt, fname = get_user_input()
    print(f"Fetching {url}...")
    html = fetch(url)
    data = extract(html, selectors)
    save(data, fmt, fname)
    print("Done.")

if __name__ == "__main__":
    main()
