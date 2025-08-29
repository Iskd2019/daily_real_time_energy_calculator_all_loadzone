import pandas as pd
from pathlib import Path
from datetime import datetime

ZONES = ["LZ_NORTH", "LZ_SOUTH", "LZ_HOUSTON", "LZ_WEST"]

def find_col(df, canonical: str) -> str:
    want = canonical.lower().replace(" ", "").replace("_", "")
    for c in df.columns:
        key = str(c).lower().replace(" ", "").replace("_", "")
        if key == want:
            return c
    aliases = {
        "settlementpointname": ["Settlement Point", "SettlementPoint", "SPP Name"],
        "settlementpointtype": ["Settlement Point Type", "SettlementPointType", "SPP Type"],
        "deliverydate": ["Delivery Date", "DeliveryDate", "Operating Day", "DeliveryDay"],
    }
    for alt in aliases.get(want, []):
        for c in df.columns:
            if str(c).strip().lower() == alt.strip().lower():
                return c
    raise KeyError(f"Required column '{canonical}' not found. Columns present: {list(df.columns)}")

def parse_delivery_date(series) -> pd.Series:
    parsed = pd.to_datetime(series, errors="coerce")
    mask = parsed.isna()
    if mask.any():
        parsed2 = pd.to_datetime(series.astype(str).str.strip(), errors="coerce", infer_datetime_format=True)
        parsed = parsed.fillna(parsed2)
    return parsed.dt.date

def export_by_zone_for_date(xlsx_path: Path, target_date_str: str, output_dir: Path) -> dict:
    try:
        target_date = datetime.strptime(target_date_str, "%m/%d/%Y").date()
    except ValueError:
        target_date = pd.to_datetime(target_date_str).date()

    xls = pd.read_excel(xlsx_path, sheet_name=None)  # read all sheets
    frames = []
    for name, df in xls.items():
        if df is None or len(df) == 0:
            continue
        spn_c = find_col(df, "Settlement Point Name")
        spt_c = find_col(df, "Settlement Point Type")
        dd_c  = find_col(df, "Delivery Date")

        keep = df.rename(columns={
            spn_c: "Settlement Point Name",
            spt_c: "Settlement Point Type",
            dd_c:  "Delivery Date",
        }).copy()

        keep["Delivery Date"] = parse_delivery_date(keep["Delivery Date"])
        #keep["_sheet"] = name
        frames.append(keep)

    if not frames:
        raise RuntimeError("No non-empty sheets found.")
    big = pd.concat(frames, ignore_index=True)

    filtered = big[
        (big["Settlement Point Type"] == "LZ") &
        (big["Delivery Date"] == target_date)
    ]

    output_dir.mkdir(parents=True, exist_ok=True)
    outputs, counts = {}, {}
    for zone in ZONES:
        zf = filtered[filtered["Settlement Point Name"] == zone].copy()
        out_path = output_dir / f"{target_date.isoformat()}_{zone}.csv"
        zf.to_csv(out_path, index=False, encoding="utf-8")
        outputs[zone] = str(out_path)
        counts[zone] = len(zf)

    return {"date": target_date.isoformat(), "counts": counts, "outputs": outputs, "total_rows": len(filtered)}

if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Export ERCOT LZ price CSVs for a given Delivery Date.")
    p.add_argument("--input", required=True, help="Path to Excel (multi-sheet) price file")
    p.add_argument("--date", required=True, help='Delivery Date (e.g., "07/24/2025" or "2025-07-24")')
    p.add_argument("--outdir", default=".", help="Output directory for CSVs (default: current folder)")
    args = p.parse_args()

    res = export_by_zone_for_date(Path(args.input), args.date, Path(args.outdir))
    print(res)