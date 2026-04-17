"""CSV loading and cleaning for the purchase-register analysis tool.
 
Reads uploaded CSV files, normalizes column names via a user-provided mapping,
coerces types, parses Indian-format dates, and returns a single canonical
DataFrame tagged with fiscal_year.
"""
 
from __future__ import annotations
 
from dataclasses import dataclass
from typing import BinaryIO, Iterable
 
import pandas as pd
 
# Canonical field names used everywhere downstream.
CANONICAL_FIELDS: tuple[str, ...] = (
    "party",
    "bill_no",
    "bill_date",
    "quality",
    "qty",
    "rate",
    "amount",
)
 
# Keyword hints for auto-detection (case-insensitive substring match).
_AUTO_DETECT_HINTS: dict[str, tuple[str, ...]] = {
    "party": ("party", "supplier", "vendor", "name"),
    "bill_no": ("bill no", "bill_no", "billno", "invoice no", "invoice", "voucher", "ref-entno", "entno", "entry no", "ref no"),
    "bill_date": ("date",),
    "quality": ("quality", "fabric", "item", "product"),
    "qty": ("qty", "quantity", "meter", "mtr", "mtrs"),
    "rate": ("rate", "price", "per mtr", "per meter"),
    "amount": ("amount", "total", "value", "net"),
}
 
 
@dataclass
class LoadResult:
    """Outcome of loading/cleaning one or more CSVs."""
 
    df: pd.DataFrame
    rows_in: int
    rows_out: int
 
    @property
    def rows_dropped(self) -> int:
        return self.rows_in - self.rows_out
 
 
def read_csv_bytes(file_obj: BinaryIO) -> pd.DataFrame:
    """Read a Streamlit UploadedFile (or any file-like) as a DataFrame.
 
    Tries utf-8 first, then falls back to latin-1 (common for Indian
    bookkeeping exports).
    """
    data = file_obj.read()
    # Reset pointer so the caller can re-read if needed.
    try:
        file_obj.seek(0)
    except Exception:
        pass
    from io import BytesIO
 
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(BytesIO(data), encoding=encoding, dtype=str)
        except UnicodeDecodeError:
            continue
    # Last resort: let pandas raise with a helpful message.
    return pd.read_csv(BytesIO(data), dtype=str)
 
 
def auto_detect_mapping(columns: Iterable[str]) -> dict[str, str | None]:
    """Guess a canonical-field -> csv-column mapping from column names."""
    cols = list(columns)
    lowered = {c: c.lower().strip() for c in cols}
    mapping: dict[str, str | None] = {f: None for f in CANONICAL_FIELDS}
 
    for field, hints in _AUTO_DETECT_HINTS.items():
        for col, lc in lowered.items():
            if any(h in lc for h in hints) and col not in mapping.values():
                mapping[field] = col
                break
    return mapping
 
 
def apply_mapping_and_clean(
    df_raw: pd.DataFrame,
    mapping: dict[str, str | None],
    fiscal_year: str,
) -> LoadResult:
    """Rename columns per mapping, coerce types, drop invalid rows.
 
    `mapping` keys are canonical fields, values are the CSV column name
    (or None if unmapped).
    """
    rows_in = len(df_raw)
 
    # Build a new frame with canonical columns. Missing mappings become NaN.
    data: dict[str, pd.Series] = {}
    for field in CANONICAL_FIELDS:
        src = mapping.get(field)
        if src and src in df_raw.columns:
            data[field] = df_raw[src]
        else:
            data[field] = pd.Series([pd.NA] * rows_in)
 
    df = pd.DataFrame(data)
 
    # String fields
    for col in ("party", "bill_no", "quality"):
        df[col] = df[col].astype("string").str.strip()
    # Uppercase quality for consistent grouping; Title-case party names.
    df["party"] = df["party"].str.title()
    df["quality"] = df["quality"].str.upper()
 
    # Date
    df["bill_date"] = pd.to_datetime(
        df["bill_date"], errors="coerce", dayfirst=True
    )
 
    # Numeric fields — strip currency symbols & commas first.
    for col in ("qty", "rate", "amount"):
        df[col] = (
            df[col]
            .astype("string")
            .str.replace(",", "", regex=False)
            .str.replace("\u20b9", "", regex=False)  # ₹
            .str.replace("Rs.", "", regex=False)
            .str.replace("Rs", "", regex=False)
            .str.strip()
        )
        df[col] = pd.to_numeric(df[col], errors="coerce")
 
    # If amount is missing but qty & rate present, compute it.
    calc_amount = df["qty"] * df["rate"]
    df["amount"] = df["amount"].fillna(calc_amount)
 
    # Tag year & derived month.
    df["fiscal_year"] = fiscal_year
    df["year_month"] = df["bill_date"].dt.to_period("M")
 
    # Drop rows that can't contribute to any analysis.
    mask_valid = df["party"].notna() & (df["party"] != "") & df["amount"].notna()
    df = df.loc[mask_valid].reset_index(drop=True)
 
    return LoadResult(df=df, rows_in=rows_in, rows_out=len(df))
 
 
def load_and_clean(
    uploads: dict[str, tuple[pd.DataFrame, dict[str, str | None]]],
) -> LoadResult:
    """Combine cleaned frames from all uploaded fiscal-year slots.
 
    `uploads` maps fiscal_year -> (raw_df, mapping).
    Returns a single LoadResult with concatenated data and aggregate counts.
    """
    frames: list[pd.DataFrame] = []
    rows_in = 0
    rows_out = 0
    for fy, (raw_df, mapping) in uploads.items():
        res = apply_mapping_and_clean(raw_df, mapping, fiscal_year=fy)
        frames.append(res.df)
        rows_in += res.rows_in
        rows_out += res.rows_out
 
    if not frames:
        empty = pd.DataFrame(
            columns=list(CANONICAL_FIELDS) + ["fiscal_year", "year_month"]
        )
        return LoadResult(df=empty, rows_in=0, rows_out=0)
 
    combined = pd.concat(frames, ignore_index=True)
    return LoadResult(df=combined, rows_in=rows_in, rows_out=rows_out)

