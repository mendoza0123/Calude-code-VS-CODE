# Calude-code-VS-CODE
# Purchase Register Analyzer
 
A Streamlit dashboard for analysing purchase-register CSVs (fabric / textile
trade) across multiple fiscal years.
 
Reproduces the five analyses from the reference spreadsheet:
 
1. **Party-wise totals** — total qty, amount, and bill count per party, ranked.
2. **Fabric-quality analysis** — totals and weighted avg rate per quality.
3. **Monthly purchase trend** — qty and amount by month, coloured by fiscal year.
4. **High-value transactions** — bills above a configurable threshold (default ₹1,00,000).
5. **Price gaps** — rate spread per quality across parties, with per-quality drilldown.
## Quick start
 
```bash
pip install -r requirements.txt
streamlit run app.py
```
 
Then open the URL it prints (usually `http://localhost:8501`) and upload your
three CSVs (`23-24`, `24-25`, `25-26`) from the sidebar. You can upload one,
two, or all three — the app works with whatever is provided.
 
## Expected CSV columns
 
Column names don't have to match exactly — the app auto-detects them based on
keywords and lets you remap any column from a sidebar expander.
 
Canonical fields:
 
| Field       | Typical CSV header        |
|-------------|---------------------------|
| `party`     | Party / Supplier / Vendor |
| `bill_no`   | Bill No / Invoice No      |
| `bill_date` | Date / Bill Date          |
| `quality`   | Quality / Fabric / Item   |
| `qty`       | Qty / Quantity / Meter    |
| `rate`      | Rate / Price              |
| `amount`    | Amount / Total / Net      |
 
Dates are parsed as Indian day-first format. Currency symbols (`₹`, `Rs.`) and
commas in numbers are handled automatically.
 
If a row has `qty` and `rate` but no `amount`, amount is computed as
`qty × rate`. Rows missing `party` or `amount` are dropped (count shown in
the sidebar).
 
## Project layout
 
```
app.py           # Streamlit entry point
analysis.py      # Pure pandas analysis functions
data_loader.py   # CSV reading, column mapping, cleaning
requirements.txt
sample_data/     # (optional) place your CSVs here for local testing
```
 
## Filters & export
 
- Sidebar filters: fiscal year, party, quality, date range, high-value threshold.
- Per-tab charts (Plotly) and tables.
- Download high-value bills as CSV from that tab.
- Download all five analyses in one Excel file from the bottom of the page.