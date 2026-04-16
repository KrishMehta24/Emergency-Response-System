"""
Run this script ONCE to pre-download Mumbai's road network and all emergency
facilities from OpenStreetMap and save them to the /data folder.

After this runs you never need an internet connection for the main app.

Usage:
    python download_map_data.py

Output:
    data/mumbai_graph.graphml      — full driveable road network for Mumbai
    data/mumbai_facilities.json    — all hospitals, police, fire stations, etc.

FIX (geocoding): Replaced graph_from_place / features_from_place with
graph_from_bbox / features_from_bbox to completely bypass Nominatim geocoding,
which intermittently returns a Point instead of a (Multi)Polygon for
"Mumbai, Maharashtra, India" and raises:
    TypeError: Nominatim did not geocode query … to a geometry of type (Multi)Polygon.

A version-aware helper (_call_bbox) handles the API difference between
osmnx 1.x  →  graph_from_bbox(north, south, east, west, ...)
osmnx 2.x  →  graph_from_bbox(bbox=(west, south, east, north), ...)
"""

import os
import json
import osmnx as ox

# ── Output folder ──────────────────────────────────────────────────────────────
DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)

GRAPH_PATH      = os.path.join(DATA_DIR, "mumbai_graph.graphml")
FACILITIES_PATH = os.path.join(DATA_DIR, "mumbai_facilities.json")

# ── Greater Mumbai bounding box ────────────────────────────────────────────────
# Covers Borivali (N) → Colaba (S), Versova (W) → Mulund (E).
# Using a bbox bypasses Nominatim polygon resolution entirely, so it is both
# faster and 100 % reliable regardless of the Nominatim result type.
BBOX_NORTH =  19.28
BBOX_SOUTH =  18.89
BBOX_EAST  =  73.00
BBOX_WEST  =  72.77

EMERGENCY_TAGS = {
    "hospital":     {"amenity": "hospital"},
    "police":       {"amenity": "police"},
    "fire_station": {"amenity": "fire_station"},
    "clinic":       {"amenity": "clinic"},
    "doctors":      {"amenity": "doctors"},
}


# ── Version-aware bbox helpers ─────────────────────────────────────────────────

def _ox_major_version():
    """Return the major version of the installed osmnx as an int."""
    try:
        return int(ox.__version__.split(".")[0])
    except Exception:
        return 1  # safe fallback


def _graph_from_bbox(**kwargs):
    """
    Call ox.graph_from_bbox in a way that works on both osmnx 1.x and 2.x.

    osmnx 1.x  →  positional args: graph_from_bbox(north, south, east, west)
    osmnx 2.x  →  keyword bbox tuple: graph_from_bbox(bbox=(west, south, east, north))
    """
    extra = {k: v for k, v in kwargs.items()
             if k not in ("north", "south", "east", "west")}
    if _ox_major_version() >= 2:
        bbox = (BBOX_WEST, BBOX_SOUTH, BBOX_EAST, BBOX_NORTH)
        return ox.graph_from_bbox(bbox=bbox, **extra)
    else:
        return ox.graph_from_bbox(
            BBOX_NORTH, BBOX_SOUTH, BBOX_EAST, BBOX_WEST, **extra
        )


def _features_from_bbox(tags):
    """
    Call ox.features_from_bbox in a way that works on both osmnx 1.x and 2.x.

    osmnx 1.x  →  features_from_bbox(north, south, east, west, tags)
    osmnx 2.x  →  features_from_bbox(bbox=(west, south, east, north), tags=tags)
    """
    if _ox_major_version() >= 2:
        bbox = (BBOX_WEST, BBOX_SOUTH, BBOX_EAST, BBOX_NORTH)
        return ox.features_from_bbox(bbox=bbox, tags=tags)
    else:
        return ox.features_from_bbox(
            BBOX_NORTH, BBOX_SOUTH, BBOX_EAST, BBOX_WEST, tags=tags
        )


# ── Downloader functions ───────────────────────────────────────────────────────

def download_graph():
    print("=" * 60)
    print("Downloading Mumbai road network from OpenStreetMap…")
    print(f"  osmnx version : {ox.__version__}")
    print(f"  Bounding box  : N={BBOX_NORTH}, S={BBOX_SOUTH}, "
          f"E={BBOX_EAST}, W={BBOX_WEST}")
    print("(This may take 2–5 minutes depending on your connection)")
    print("=" * 60)

    G = _graph_from_bbox(network_type="drive", simplify=True)
    G = ox.add_edge_speeds(G)
    G = ox.add_edge_travel_times(G)

    print(f"  Nodes : {G.number_of_nodes():,}")
    print(f"  Edges : {G.number_of_edges():,}")

    ox.save_graphml(G, GRAPH_PATH)
    print(f"  Saved → {GRAPH_PATH}")

    # Verify the saved file is loadable to catch silent corruption.
    print("  Verifying saved graph can be reloaded…", end=" ", flush=True)
    try:
        G_verify = ox.load_graphml(GRAPH_PATH)
        assert G_verify.number_of_nodes() == G.number_of_nodes(), "Node count mismatch"
        assert G_verify.number_of_edges() == G.number_of_edges(), "Edge count mismatch"
        print("OK")
    except Exception as e:
        print(f"FAILED — file may be corrupt: {e}")
        raise RuntimeError(
            f"Graph save/load verification failed: {e}\n"
            f"The file at '{GRAPH_PATH}' may be truncated or corrupt. "
            "Please check disk space and re-run this script."
        ) from e

    print()
    return G


def download_facilities():
    print("=" * 60)
    print("Downloading emergency facilities from OpenStreetMap…")
    print("=" * 60)

    all_facilities = []
    # Track seen IDs using a composite key of (element_type, osm_id) so that
    # nodes and ways with the same numeric ID are not incorrectly merged.
    seen_ids: set = set()

    for ftype, tags in EMERGENCY_TAGS.items():
        print(f"  Fetching: {ftype}…", end=" ", flush=True)
        try:
            gdf   = _features_from_bbox(tags=tags)
            count = 0

            for _, row in gdf.iterrows():
                try:
                    geom = row.geometry
                    if geom is None:
                        continue

                    # Resolve lat/lon from Point or polygon centroid.
                    if geom.geom_type == "Point":
                        f_lat, f_lon = geom.y, geom.x
                    else:
                        c = geom.centroid
                        f_lat, f_lon = c.y, c.x

                    # Resolve a human-readable name.
                    name = row.get("name", None)
                    if not name or str(name).strip() == "nan":
                        name = f"{ftype.replace('_', ' ').title()} (unnamed)"

                    # Build a stable composite key from the DataFrame index.
                    # OSMnx sets index to (element_type, osmid), e.g. ('node', 123456).
                    raw_index = row.name
                    if isinstance(raw_index, tuple):
                        composite_id = f"{raw_index[0]}:{raw_index[1]}"
                    else:
                        composite_id = str(raw_index)

                    if composite_id in seen_ids:
                        continue
                    seen_ids.add(composite_id)

                    all_facilities.append({
                        "name":   str(name),
                        "type":   ftype,
                        "lat":    round(f_lat, 6),
                        "lon":    round(f_lon, 6),
                        "osm_id": composite_id,
                    })
                    count += 1

                except Exception:
                    continue  # skip malformed individual records

            print(f"{count} found")

        except Exception as e:
            print(f"FAILED ({e})")

    with open(FACILITIES_PATH, "w", encoding="utf-8") as f:
        json.dump(all_facilities, f, ensure_ascii=False, indent=2)

    print(f"\n  Total facilities saved : {len(all_facilities)}")
    print(f"  Saved → {FACILITIES_PATH}\n")


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    download_graph()
    download_facilities()
    print("=" * 60)
    print("Done! You can now run the main app fully offline.")
    print("=" * 60)