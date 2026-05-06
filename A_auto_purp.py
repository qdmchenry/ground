from __future__ import print_function
import requests
import os
import pandas as pd
import datetime
import numpy as np
import csv
import json
import glob
import re
import time

#4F15D3C5-51F3-11F0-81BE-42010A80001F

# Date range: June 1 - July 31, 2025
start_date = datetime.datetime(2025, 6, 1, tzinfo=datetime.timezone.utc)
end_date = datetime.datetime(2025, 7, 31, tzinfo=datetime.timezone.utc)
date_list = []
d = start_date
while d <= end_date:
    date_list.append(d)
    d += datetime.timedelta(days=1)
print("Will process {} days: {} to {}".format(len(date_list), start_date.strftime('%Y-%m-%d'), end_date.strftime('%Y-%m-%d')))

# Get sensor metadata
my_headers = {'Content-Type':'application/json','X-API-Key' : '4F15D3C5-51F3-11F0-81BE-42010A80001F',
              'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/92.0.4515.131 Safari/537.36'}

purple_request = (
    "https://api.purpleair.com/v1/sensors"
    "?fields=name,latitude,longitude"
    "&nwlat=71.289324&nwlng=-177.912008&selat=54.730463&selng=-128.75775"
)
response = requests.get(purple_request, headers=my_headers)
p = response.json()
print(p)


Alaska_sites_details = pd.DataFrame(p['data'], columns=p['fields'])

for _, row in Alaska_sites_details.iterrows():
        if "DEC" in row['name'] or "Dec" in row['name']:
            Alaska_sites_details.drop(_, inplace=True)
print(Alaska_sites_details)


# Download daily historical data for each sensor
def download_historical_PurpleAir_PM25(dir_PurpleAir_raw, start_timestamp, end_timestamp, target_date_str):

    for _, row in Alaska_sites_details.iterrows():
        sensor_index = row['sensor_index']
        sensor_name = re.sub(r'[^A-Za-z0-9_\-]', '_', row['name'])

        url = (
            "https://api.purpleair.com/v1/sensors/{}/history/csv"
            "?start_timestamp={}&end_timestamp={}"
            "&average=1440"
            "&fields=pm2.5_alt_a|3.4,pm2.5_alt_b|3.4,humidity_a,humidity_b"
        ).format(sensor_index, start_timestamp, end_timestamp)

        response = requests.get(url, headers=my_headers)
        if response.status_code == 200:
            fname_csv = os.path.join(dir_PurpleAir_raw, "PPAir_PM25_{}_{}.csv".format(sensor_name, target_date_str))
            with open(fname_csv, "w", newline='') as f:
                f.write(response.text)

            # Check if we actually got data rows
            lines = response.text.strip().split('\n')
            if len(lines) > 1:
                print("Downloaded {} record(s) for sensor: {} on {}".format(len(lines) - 1, sensor_name, target_date_str))
            else:
                print("No historical data for sensor: {} on {}".format(sensor_name, target_date_str))
                os.remove(fname_csv)
        else:
            print("Failed to fetch data for {}, status code: {}, response: {}".format(
                sensor_name, response.status_code, response.text[:200]))

        # Rate limit: PurpleAir allows ~1 request per second for historical
        time.sleep(1)


def two_channels_processing(dir_PurpleAir_raw, dir_PurpleAir_merge, target_date_str):
    bigfile = []
    csv_files = glob.glob(os.path.join(dir_PurpleAir_raw, "PPAir_PM25_*_{}.csv".format(target_date_str)))

    for file in csv_files:
        print("Processing {}".format(file))
        fname = os.path.basename(file)
        sensor_name = fname[len("PPAir_PM25_") : -len("_{}.csv".format(target_date_str))]
        sensor_name = sensor_name.replace("_", " ")

        # Get lat/lon from the sensor metadata
        match = Alaska_sites_details[Alaska_sites_details['name'].apply(
            lambda n: re.sub(r'[^A-Za-z0-9_\-]', '_', n)) == fname[len("PPAir_PM25_") : -len("_{}.csv".format(target_date_str))]]
        if match.empty:
            print("Could not find metadata for {}, skipping.".format(sensor_name))
            continue
        lat = match.iloc[0]['latitude']
        lon = match.iloc[0]['longitude']
        sensor_index = match.iloc[0]['sensor_index']

        try:
            obsdata = pd.read_csv(file)
        except Exception as e:
            print("Could not read file {}, skipping. ERROR: {}".format(file, e))
            continue

        if obsdata.empty:
            print("Skipping file {} - empty data".format(file))
            continue

        # History CSV returns: time_stamp, pm2.5_alt_a|3.4, pm2.5_alt_b|3.4, humidity_a, humidity_b
        required_columns = ['pm2.5_alt_a|3.4', 'pm2.5_alt_b|3.4', 'humidity_a', 'time_stamp']
        if not all(col in obsdata.columns for col in required_columns):
            print("Skipping file {} due to missing cols: {}".format(file, obsdata.columns.tolist()))
            continue

        # Process each row
        for idx, row in obsdata.iterrows():
            try:
                ts = int(row['time_stamp'])
                UTC_time = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                AK_time = (datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc) - datetime.timedelta(hours=8)).strftime('%Y-%m-%dT%H:%M:%SZ')
            except Exception as e:
                print("Timestamp conversion error in file {}: {}".format(file, e))
                continue

            try:
                a = float(row['pm2.5_alt_a|3.4'])
                b = float(row['pm2.5_alt_b|3.4'])
                rh = float(row['humidity_a'])
            except (ValueError, TypeError):
                continue

            if a == 0 or b == 0 or rh == 0:
                continue

            absolute_difference = abs(a - b)
            percent_difference = (absolute_difference * 2) / (a + b) if (a + b) != 0 else 1
            average = (a + b) / 2
            relative_humidity = rh
            corrected_PM25 = 0.524 * average - 0.0862 * relative_humidity + 5.75

            if (absolute_difference <= 5 or percent_difference <= 0.1) and not np.isnan(corrected_PM25):
                avg_value = corrected_PM25
            else:
                avg_value = np.nan

            df_row = pd.DataFrame([{
                'sensor_index': sensor_index,
                'time_stamp': AK_time,
                'AveragePM2.5': avg_value,
                'SiteName': sensor_name,
                'Latitude': lat,
                'Longitude': lon
            }])

            bigfile.append(df_row)

    # Merge and write output
    if bigfile:
        frame = pd.concat(bigfile, ignore_index=True)
        frame = frame.dropna(subset=['AveragePM2.5'])
        merged_csv = os.path.join(dir_PurpleAir_merge, "PPAir_PM25_merged_{}.csv".format(target_date_str))
        frame.to_csv(merged_csv, index=False)

        # Also compute daily average per sensor for comparison
        daily_avg = frame.groupby(['sensor_index', 'SiteName', 'Latitude', 'Longitude']).agg(
            DailyAvgPM25=('AveragePM2.5', 'mean'),
            HourlyCount=('AveragePM2.5', 'count')
        ).reset_index()

        with open(os.path.join(dir_PurpleAir_merge, "converted.json"), 'w') as json_file:
            json.dump(daily_avg.to_dict(orient='records'), json_file, indent=4)

        print("Wrote {} sensor daily averages for {}".format(len(daily_avg), target_date_str))
    else:
        print("No valid data to merge for {}".format(target_date_str))


# Loop through each date
for target_date in date_list:
    target_date_str = target_date.strftime('%Y%m%d')
    start_timestamp = int(target_date.timestamp())
    end_timestamp = int((target_date + datetime.timedelta(days=1)).timestamp())

    dir_PurpleAir_raw = './purple/raw_{}/'.format(target_date_str)
    dir_PurpleAir_merge = './purple/merged_{}'.format(target_date_str)

    # Ensure output directories exist
    if not os.path.exists(dir_PurpleAir_raw):
        os.makedirs(dir_PurpleAir_raw)
    if not os.path.exists(dir_PurpleAir_merge):
        os.makedirs(dir_PurpleAir_merge)

    print("\n" + "=" * 80)
    print("Processing date: {} ({})".format(target_date_str, target_date.strftime('%B %d, %Y')))
    print("=" * 80)

    # download_historical_PurpleAir_PM25(dir_PurpleAir_raw, start_timestamp, end_timestamp, target_date_str)
    two_channels_processing(dir_PurpleAir_raw, dir_PurpleAir_merge, target_date_str)

print("\n✓ All {} dates processed!".format(len(date_list)))