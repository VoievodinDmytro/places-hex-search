import requests
import csv
import time
import json
import os
from pathlib import Path

CONFIG_PATH = r"C:\Users\Dell\maps-pipeline\enrich_config.json"
HEX_CSV = r"C:\Users\Dell\Desktop\china_shops_archive\bottomup_hex_grid.csv"
OUTPUT = r"C:\Users\Dell\Desktop\china_shops_archive\places_unique.csv"
PROGRESS = r"C:\Users\Dell\Desktop\china_shops_archive\search_progress.json"

KEYWORDS = ["chiński market", "chiński", "Chinese Shopping"]
LEVEL_RADIUS = {0: 48500, 1: 18300, 2: 6900, 3: 2620}
PRICE = 0.032

with open(CONFIG_PATH) as f:
    API_KEY = json.load(f)["api_key"]

def load_hexes():
    hexes = []
    with open(HEX_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            hexes.append(row)
    return hexes

def load_progress():
    if os.path.exists(PROGRESS):
        with open(PROGRESS) as f:
            data = json.load(f)
            return set(data["done"]), data.get("total_requests", 0)
    return set(), 0

def save_progress(done_keys, total_requests):
    with open(PROGRESS, "w") as f:
        json.dump({"done": list(done_keys), "total_requests": total_requests}, f)

def load_existing_places():
    places = {}
    if os.path.exists(OUTPUT):
        with open(OUTPUT, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                places[row["place_id"]] = {
                    **row,
                    "found_hexes": row["found_hexes"].split("|") if row["found_hexes"] else [],
                    "found_keywords": row["found_keywords"].split("|") if row["found_keywords"] else [],
                }
    return places

def text_search(query, lat, lng, radius):
    url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
    params = {"query": query, "location": f"{lat},{lng}", "radius": radius, "key": API_KEY, "language": "pl"}
    results = []
    while True:
        resp = requests.get(url, params=params, timeout=15).json()
        results.extend(resp.get("results", []))
        token = resp.get("next_page_token")
        if not token:
            break
        time.sleep(2)
        params = {"pagetoken": token, "key": API_KEY}
    return results

def save_output(places):
    fields = ["place_id", "name", "address", "lat", "lng", "types",
              "rating", "ratings_count", "business_status", "open_now",
              "price_level", "found_hexes", "found_keywords"]
    with open(OUTPUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for p in places.values():
            row = dict(p)
            row["found_hexes"] = "|".join(p["found_hexes"])
            row["found_keywords"] = "|".join(p["found_keywords"])
            w.writerow(row)

def main():
    hexes = load_hexes()
    done_keys, total_requests = load_progress()
    all_places = load_existing_places()

    total_combos = len(hexes) * len(KEYWORDS)
    combo_i = 0

    for hex_row in hexes:
        lat = float(hex_row["lat"])
        lng = float(hex_row["lng"])
        level = int(hex_row["level"])
        radius = LEVEL_RADIUS.get(level, 18300)
        hex_id = f"{lat:.4f},{lng:.4f}"

        for keyword in KEYWORDS:
            combo_i += 1
            key = f"{hex_id}|{keyword}"
            if key in done_keys:
                print(f"[{combo_i}/{total_combos}] skip {hex_id} | '{keyword}'")
                continue

            print(f"[{combo_i}/{total_combos}] L{level} {hex_id} | '{keyword}' ...", end=" ", flush=True)
            try:
                results = text_search(keyword, lat, lng, radius)
                total_requests += 1
            except Exception as e:
                print(f"ERROR: {e}")
                continue

            new_count = 0
            for p in results:
                pid = p["place_id"]
                loc = p["geometry"]["location"]
                if pid not in all_places:
                    all_places[pid] = {
                        "place_id": pid,
                        "name": p.get("name", ""),
                        "address": p.get("formatted_address", ""),
                        "lat": loc["lat"],
                        "lng": loc["lng"],
                        "types": "|".join(p.get("types", [])),
                        "rating": p.get("rating", ""),
                        "ratings_count": p.get("user_ratings_total", ""),
                        "business_status": p.get("business_status", ""),
                        "open_now": p.get("opening_hours", {}).get("open_now", ""),
                        "price_level": p.get("price_level", ""),
                        "found_hexes": [hex_id],
                        "found_keywords": [keyword],
                    }
                    new_count += 1
                else:
                    if hex_id not in all_places[pid]["found_hexes"]:
                        all_places[pid]["found_hexes"].append(hex_id)
                    if keyword not in all_places[pid]["found_keywords"]:
                        all_places[pid]["found_keywords"].append(keyword)

            print(f"found {len(results)} (+{new_count} new) | total unique: {len(all_places)}")

            done_keys.add(key)
            time.sleep(0.05)

            if combo_i % 10 == 0:
                save_progress(done_keys, total_requests)
                save_output(all_places)

    save_progress(done_keys, total_requests)
    save_output(all_places)

    print(f"\n=== Done ===")
    print(f"Requests: {total_requests}  Cost: ${total_requests * PRICE:.2f}")
    print(f"Unique places: {len(all_places)}")
    print(f"Saved: {OUTPUT}")

if __name__ == "__main__":
    main()
