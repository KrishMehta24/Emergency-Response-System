"""
Run this script ONCE to pre-download Mumbai's road network and all emergency
facilities from OpenStreetMap and save them to the /data folder.

After this runs you never need an internet connection for the main app.

Usage:
    python download_map_data.py

Output:
    data/mumbai_graph.graphml      — full driveable road network for Mumbai
    data/mumbai_facilities.json    — all hospitals, police, fire stations, etc.
"""

import os
import json
import math
import osmnx as ox

# ── Output folder ──────────────────────────────────────────────────────────────
DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)

GRAPH_PATH      = os.path.join(DATA_DIR, "mumbai_graph.graphml")
FACILITIES_PATH = os.path.join(DATA_DIR, "mumbai_facilities.json")

# ── Area to cover ──────────────────────────────────────────────────────────────
# Using the official OSM place boundary for Greater Mumbai.
# This covers all suburbs — Borivali to Colaba, Mulund to Andheri.
PLACE = "Mumbai, Maharashtra, India"

EMERGENCY_TAGS = {
    "hospital":     {"amenity": "hospital"},
    "police":       {"amenity": "police"},
    "fire_station": {"amenity": "fire_station"},
    "clinic":       {"amenity": "clinic"},
    "doctors":      {"amenity": "doctors"},
}


def download_graph():
    print("=" * 60)
    print("Downloading Mumbai road network from OpenStreetMap…")
    print("(This may take 2–5 minutes depending on your connection)")
    print("=" * 60)

    G = ox.graph_from_place(PLACE, network_type="drive", simplify=True)
    G = ox.add_edge_speeds(G)
    G = ox.add_edge_travel_times(G)

    print(f"  Nodes : {G.number_of_nodes():,}")
    print(f"  Edges : {G.number_of_edges():,}")

    ox.save_graphml(G, GRAPH_PATH)
    print(f"  Saved → {GRAPH_PATH}\n")
    return G


def download_facilities():
    print("=" * 60)
    print("Downloading emergency facilities from OpenStreetMap…")
    print("=" * 60)

    all_facilities = []
    seen_ids = set()

    for ftype, tags in EMERGENCY_TAGS.items():
        print(f"  Fetching: {ftype}…", end=" ", flush=True)
        try:
            gdf = ox.features_from_place(PLACE, tags=tags)
            count = 0
            for _, row in gdf.iterrows():
                try:
                    geom = row.geometry
                    if geom is None:
                        continue
                    if geom.geom_type == "Point":
                        f_lat, f_lon = geom.y, geom.x
                    else:
                        c = geom.centroid
                        f_lat, f_lon = c.y, c.x

                    name = row.get("name", None)
                    if not name or str(name) == "nan":
                        name = f"{ftype.replace('_', ' ').title()} (unnamed)"

                    osm_id = str(row.name)
                    if osm_id in seen_ids:
                        continue
                    seen_ids.add(osm_id)

                    all_facilities.append({
                        "name":   str(name),
                        "type":   ftype,
                        "lat":    round(f_lat, 6),
                        "lon":    round(f_lon, 6),
                        "osm_id": osm_id,
                    })
                    count += 1
                except Exception:
                    continue
            print(f"{count} found")
        except Exception as e:
            print(f"FAILED ({e})")

    with open(FACILITIES_PATH, "w", encoding="utf-8") as f:
        json.dump(all_facilities, f, ensure_ascii=False, indent=2)

    print(f"\n  Total facilities saved : {len(all_facilities)}")
    print(f"  Saved → {FACILITIES_PATH}\n")


if __name__ == "__main__":
    download_graph()
    download_facilities()
    print("=" * 60)
    print("Done! You can now run the main app fully offline.")
    print("=" * 60)
