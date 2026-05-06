import requests
import json
from datetime import datetime, timedelta
import argparse
import re
import os

parser = argparse.ArgumentParser()

parser.add_argument("--start", help="Start date in format YYYYMMDD (e.g., 20250601)")
parser.add_argument("--end", help="End date in format YYYYMMDD (e.g., 20250630)")

args = parser.parse_args()

#202506010000
#2025-06-01T00:00:00
def parseArgs(start, end) -> list[str]:
    start, end = str(start), str(end)

    startYear = start[0:4]
    startMonth = start[4:6]
    startDay = start[6:8]
    startHrs = start[8:10]
    startMins = start[10:12] # dont forget append seconds :00

    endYear = end[0:4]
    endMonth = end[4:6]
    endDay = end[6:8]
    endHrs = end[8:10]
    endMins = end[10:12] 
    
    def createAPIdates(a, b, c, d, e) -> str:
        s = f"{a}-{b}-{c}T{d}:{e}:00"
        return s
    return [createAPIdates(startYear, startMonth, startDay, startHrs, startMins), createAPIdates(endYear, endMonth, endDay, endHrs, endMins)]

dates = parseArgs(args.start, args.end)
start, end = dates[0], dates[1]

# Create output directory for daily JSON files
output_dir = "ground_sensor_daily"
os.makedirs(output_dir, exist_ok=True)





"""
Daniel - 
This script downloads daily PM2.5 sensor data for a date range.
Each day is saved to a separate JSON file for later monthly averaging.

Usage:
    python dec_dl.py --start 20250601 --end 20250630

This will download data for each day in June 2025 and save to ground_sensor_daily/ folder.
"""

def dl_single_day(date_str, output_dir):
    """
    Download data for a single day.
    
    Parameters:
    -----------
    date_str : str
        Date in format YYYY-MM-DD
    output_dir : str
        Directory to save JSON files
    """
    # API expects format: 2025-06-01T00:00:00 to 2025-06-01T23:59:59
    start_time = f"{date_str}T00:00:00"
    end_time = f"{date_str}T23:59:59"
    
    base_url = f"https://dec.alaska.gov/applications/air/airvision/api/averagedata?interval=001d&start={start_time}&end={end_time}"
    my_headers = {
        "apikey": "79BDAF3D-9615-4D59-90CF-1CBC1DA7EAC0",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "text/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:142.0) Gecko/20100101 Firefox/142.0"
    }

    print(f"Downloading data for {date_str}...")
    response = requests.get(base_url, headers=my_headers)
    
    if response.status_code != 200:
        print(f"  ERROR: HTTP {response.status_code}")
        return False
    
    data = response.json()
    
    # Filter for PM25 only
    pm25_data = [entry for entry in data if entry.get('ParameterName') == 'PM25']
    
    # Save to JSON file
    output_file = os.path.join(output_dir, f"sensors_{date_str.replace('-', '')}.json")
    with open(output_file, 'w') as f:
        json.dump(pm25_data, f, indent=2)
    
    print(f"  ✓ Saved {len(pm25_data)} PM2.5 records to {output_file}")
    return True


def dl():
    """Download daily data for the entire date range."""
    # Parse start and end dates
    start_date = datetime.strptime(args.start, "%Y%m%d")
    end_date = datetime.strptime(args.end, "%Y%m%d")
    
    print("=" * 80)
    print("DOWNLOADING DAILY GROUND SENSOR DATA")
    print("=" * 80)
    print(f"Date range: {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}")
    print(f"Output directory: {output_dir}")
    print("=" * 80 + "\n")
    
    # Download data for each day
    current_date = start_date
    success_count = 0
    fail_count = 0
    
    while current_date <= end_date:
        date_str = current_date.strftime('%Y-%m-%d')
        
        if dl_single_day(date_str, output_dir):
            success_count += 1
        else:
            fail_count += 1
        
        # Move to next day
        current_date += timedelta(days=1)
    
    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Total days processed: {success_count + fail_count}")
    print(f"Successful downloads: {success_count}")
    print(f"Failed downloads: {fail_count}")
    print("=" * 80)


def dl_old():
    base_url = f"https://dec.alaska.gov/applications/air/airvision/api/averagedata?interval=001d&start={start}&end={end}"
    my_headers = {
        "apikey": "79BDAF3D-9615-4D59-90CF-1CBC1DA7EAC0",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "text/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:142.0) Gecko/20100101 Firefox/142.0"
    }

    response = requests.get(base_url, headers=my_headers)
    data = response.json()

    # get record with max FinalValue per site for a given parameter ---
    def get_max_by_value(data, param_name, value_field='FinalValue'):
        groups = {}
        for entry in data:
            if entry.get('ParameterName') != param_name:
                continue

            site = entry.get('SiteName')
            if not site:
                continue

            # get numeric value to compare
            try:
                val = float(entry.get(value_field))
            except Exception:
                continue

            current = groups.get(site)
            if current is None or val > float(current.get(value_field, float('-inf'))):
                # store the full entry (retain all fields) instead of filtering by keep
                groups[site] = dict(entry)

        return list(groups.values())
    
    for entry in data:
        if entry['ParameterName'] != 'PM25':
            del entry


    # write json
    with open('dec_quants_filtered_PM25.json', 'w') as f:
        json.dump(data, f, indent=4)

    

    # write geojson
    def write_geojson(records, outpath):
        geo = {"type": "FeatureCollection", "features": []}
        for rec in records:
            lat = rec.get('Latitude')
            lon = rec.get('Longitude')
            if lat is None or lon is None:
                continue
            try:
                latf = float(lat)
                lonf = float(lon)
            except Exception:
                continue
            props = {k: v for k, v in rec.items() if k not in ('Latitude', 'Longitude')}
            feature = {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lonf, latf]},
                "properties": props
            }
            geo['features'].append(feature)
        with open(outpath, 'w', encoding='utf-8') as fg:
            json.dump(geo, fg, indent=4)
        print(f'Wrote {len(geo["features"]) } features to {outpath}')

   # write_geojson(data, 'dec_quants_filtered_PM25.geojson')

if __name__ == "__main__":
    dl()

