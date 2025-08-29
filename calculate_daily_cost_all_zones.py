import pandas as pd
import os
import glob
import re
from typing import Dict, List

# -------- Configuration --------
# Map each Load Zone to its price CSV (adjust names/dates as needed)
PRICE_FILES = {
    "LZ_HOUSTON": "2025-08-23_LZ_HOUSTON.csv",
    "LZ_WEST":    "2025-08-23_LZ_WEST.csv",
    "LZ_NORTH":   "2025-08-23_LZ_NORTH.csv",
    "LZ_SOUTH":   "2025-08-23_LZ_SOUTH.csv",
}

# Where your IntervalData files live (e.g., "IntervalData (1)LZ_HOUSTON.csv")
USAGE_FOLDER = "."

# Output folders / files
MERGED_ROOT = "merged_outputs"
PER_ESIID_SUMMARY_ALL = "summary_total_cost_ALL_ZONES.csv"       # per ESIID, per file, with Zone column
ZONE_TOTALS_SUMMARY    = "summary_zone_totals_AND_GRAND_TOTAL.csv"  # per-zone totals + grand total

# Strict filename pattern: IntervalData (N)LZ_ZONE.csv
FILENAME_PATTERN = re.compile(r'^IntervalData\s*\(\d+\)LZ_(HOUSTON|WEST|NORTH|SOUTH)\.csv$', re.IGNORECASE)
# --------------------------------


def prepare_price_df(price_file: str) -> pd.DataFrame:
    """Load price CSV and compute Interval Start + normalized Settlement Point Price ($/kWh)."""
    df_price = pd.read_csv(price_file)
    df_price['Settlement Point Price'] = pd.to_numeric(df_price['Settlement Point Price'], errors='coerce') / 1000
    df_price['Delivery Date'] = pd.to_datetime(df_price['Delivery Date'])
    df_price['Interval Start'] = df_price.apply(
        lambda row: row['Delivery Date'] + pd.Timedelta(hours=row['Delivery Hour'] - 1,
                                                        minutes=(row['Delivery Interval'] - 1) * 15),
        axis=1
    )
    return df_price[['Interval Start', 'Settlement Point Price']]


def usage_files_for_zone(zone_tag: str, usage_folder: str) -> List[str]:
    """Return usage files strictly matching 'IntervalData (N)LZ_<ZONE>.csv'."""
    all_usage = glob.glob(os.path.join(usage_folder, f"IntervalData*{zone_tag}.csv"))
    return [f for f in all_usage if FILENAME_PATTERN.match(os.path.basename(f))]


def process_zone(zone_tag: str,
                 price_file: str,
                 usage_folder: str,
                 merged_root: str) -> pd.DataFrame:
    """
    For a single zone:
      - Merge each usage file with price by Interval Start
      - Write per-file merged CSV into merged_outputs/<ZONE>/
      - Return a DataFrame of per-ESIID totals with columns [Zone, ESIID, Total Cost ($), Source File]
    """
    price_df = prepare_price_df(price_file)

    merged_folder = os.path.join(merged_root, zone_tag)
    os.makedirs(merged_folder, exist_ok=True)

    per_file_costs = []

    for usage_file in usage_files_for_zone(zone_tag, usage_folder):
        try:
            df_usage = pd.read_csv(usage_file)
            df_usage['USAGE_DATE'] = pd.to_datetime(df_usage['USAGE_DATE'])
            df_usage['USAGE_START_TIME'] = pd.to_timedelta(df_usage['USAGE_START_TIME'] + ":00")
            df_usage['Interval Start'] = df_usage['USAGE_DATE'] + df_usage['USAGE_START_TIME']
            df_usage['USAGE_KWH'] = pd.to_numeric(df_usage['USAGE_KWH'], errors='coerce')
            df_usage['ESIID'] = df_usage['ESIID'].astype(str).str.strip("'")

            merged_df = pd.merge(df_usage, price_df, on='Interval Start', how='inner')
            merged_df['COST'] = merged_df['USAGE_KWH'] * merged_df['Settlement Point Price']
            merged_df['ESIID'] = merged_df['ESIID'].astype(str)

            # Save merged detail per file
            base_name = os.path.splitext(os.path.basename(usage_file))[0]
            merged_output_file = os.path.join(merged_folder, f"{base_name}_merged.csv")
            merged_df.to_csv(merged_output_file, index=False)

            # Per-file totals by ESIID
            total_cost = merged_df.groupby('ESIID', as_index=False)['COST'].sum()
            total_cost['Zone'] = zone_tag
            total_cost['Source File'] = base_name
            total_cost.rename(columns={'COST': 'Total Cost ($)'}, inplace=True)
            per_file_costs.append(total_cost[['Zone', 'ESIID', 'Total Cost ($)', 'Source File']])

            print(f"[{zone_tag}] Processed: {usage_file}")

        except Exception as e:
            print(f"[{zone_tag}] Error processing {usage_file}: {e}")

    if per_file_costs:
        return pd.concat(per_file_costs, ignore_index=True)
    else:
        return pd.DataFrame(columns=['Zone', 'ESIID', 'Total Cost ($)', 'Source File'])


def main():
    os.makedirs(MERGED_ROOT, exist_ok=True)

    # Run for each zone and collect per-ESIID totals
    per_zone_results: Dict[str, pd.DataFrame] = {}
    for zone, price_path in PRICE_FILES.items():
        if not os.path.exists(price_path):
            print(f"[WARN] Price file missing for {zone}: {price_path} (skipping zone)")
            per_zone_results[zone] = pd.DataFrame(columns=['Zone', 'ESIID', 'Total Cost ($)', 'Source File'])
            continue

        df_zone = process_zone(zone, price_path, USAGE_FOLDER, MERGED_ROOT)
        per_zone_results[zone] = df_zone

    # ---- 1) Write combined per-ESIID summary across all zones ----
    combined = pd.concat(per_zone_results.values(), ignore_index=True)
    combined.to_csv(PER_ESIID_SUMMARY_ALL, index=False)
    print(f"\nPer-ESIID summary written: {PER_ESIID_SUMMARY_ALL}")

    # ---- 2) Compute zone totals and grand total ----
    # Zone total = sum of all ESIID totals across all files for that zone
    zone_totals = (
        combined.groupby('Zone', as_index=False)['Total Cost ($)']
        .sum()
        .sort_values('Zone')
    )

    grand_total = zone_totals['Total Cost ($)'].sum()

    # Append a GRAND TOTAL row
    zone_totals_with_grand = pd.concat(
        [zone_totals, pd.DataFrame([{'Zone': 'ALL_ZONES_TOTAL', 'Total Cost ($)': grand_total}])],
        ignore_index=True
    )

    zone_totals_with_grand.to_csv(ZONE_TOTALS_SUMMARY, index=False)
    print(f"Zone totals + Grand total written: {ZONE_TOTALS_SUMMARY}")


if __name__ == "__main__":
    main()