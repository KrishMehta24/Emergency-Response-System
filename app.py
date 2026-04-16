import streamlit as st
import osmnx as ox
import networkx as nx
import folium
from streamlit_folium import st_folium
import json
import math
import os
import logging

st.set_page_config(
    page_title="Emergency Response System",
    page_icon="🚨",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Share+Tech+Mono&family=Barlow+Condensed:wght@400;600;700&family=Barlow:wght@300;400;500&display=swap');

:root {
    --red:    #e63946;
    --amber:  #f4a261;
    --green:  #2ec4b6;
    --blue:   #457b9d;
    --dark:   #0d1117;
    --panel:  #161b22;
    --border: #30363d;
    --text:   #c9d1d9;
    --muted:  #8b949e;
}

html, body, [data-testid="stAppViewContainer"] {
    background: var(--dark) !important;
    color: var(--text) !important;
    font-family: 'Barlow', sans-serif;
}

[data-testid="stSidebar"] {
    background: var(--panel) !important;
    border-right: 1px solid var(--border);
}

h1, h2, h3 { font-family: 'Barlow Condensed', sans-serif; letter-spacing: 0.05em; }

.metric-card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 16px 20px;
    margin: 6px 0;
}
.metric-label {
    font-family: 'Share Tech Mono', monospace;
    font-size: 11px;
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.1em;
}
.metric-value {
    font-family: 'Barlow Condensed', sans-serif;
    font-size: 32px;
    font-weight: 700;
    color: var(--green);
    line-height: 1.1;
}
.metric-unit { font-size: 14px; color: var(--muted); }

.alert-banner {
    background: linear-gradient(135deg, #1a0a0a, #2d1010);
    border: 1px solid var(--red);
    border-left: 4px solid var(--red);
    border-radius: 6px;
    padding: 12px 16px;
    margin: 8px 0;
    font-family: 'Share Tech Mono', monospace;
    font-size: 13px;
    color: #ff6b6b;
}
.info-banner {
    background: linear-gradient(135deg, #0a1a1f, #0d2433);
    border: 1px solid var(--blue);
    border-left: 4px solid var(--blue);
    border-radius: 6px;
    padding: 12px 16px;
    margin: 8px 0;
    font-family: 'Share Tech Mono', monospace;
    font-size: 13px;
    color: #a8d8ea;
}
.success-banner {
    background: linear-gradient(135deg, #0a1f1a, #0d2d26);
    border: 1px solid var(--green);
    border-left: 4px solid var(--green);
    border-radius: 6px;
    padding: 12px 16px;
    margin: 8px 0;
    font-family: 'Share Tech Mono', monospace;
    font-size: 13px;
    color: #56e0d0;
}

.stButton > button {
    background: var(--red) !important;
    color: white !important;
    border: none !important;
    border-radius: 4px !important;
    font-family: 'Barlow Condensed', sans-serif !important;
    font-size: 16px !important;
    font-weight: 600 !important;
    letter-spacing: 0.08em !important;
    padding: 10px 24px !important;
    width: 100% !important;
    transition: all 0.2s !important;
}
.stButton > button:hover {
    background: #c1121f !important;
    transform: translateY(-1px);
    box-shadow: 0 4px 12px rgba(230,57,70,0.4) !important;
}

.stSelectbox > div, .stNumberInput > div > div {
    background: var(--panel) !important;
    border: 1px solid var(--border) !important;
    border-radius: 4px !important;
    color: var(--text) !important;
}

.section-title {
    font-family: 'Barlow Condensed', sans-serif;
    font-size: 13px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.15em;
    color: var(--muted);
    margin: 20px 0 8px;
    border-bottom: 1px solid var(--border);
    padding-bottom: 6px;
}

.facility-item {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 10px 14px;
    margin: 4px 0;
    font-size: 13px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}
.facility-name { font-weight: 500; color: var(--text); }
.facility-dist { font-family: 'Share Tech Mono', monospace; font-size: 11px; color: var(--muted); }

[data-testid="stRadio"] label { color: var(--text) !important; }
[data-testid="stMarkdownContainer"] p { color: var(--text); }

@keyframes pulse {
    0%,100% { opacity:1; transform:scale(1); }
    50% { opacity:0.5; transform:scale(1.4); }
}
</style>
""", unsafe_allow_html=True)

# ── Constants ──────────────────────────────────────────────────────────────────
GRAPH_PATH      = "data/mumbai_graph.graphml"
FACILITIES_PATH = "data/mumbai_facilities.json"

MUMBAI_CONGESTION_FACTOR = 3.0

# Effective speed range after congestion factor (used in display comment)
# 30 kph / 3.0 = 10 kph,  50 kph / 3.0 = ~17 kph — consistent with sidebar note
EFFECTIVE_SPEED_LOW  = int(30 / MUMBAI_CONGESTION_FACTOR)   # 10
EFFECTIVE_SPEED_HIGH = int(50 / MUMBAI_CONGESTION_FACTOR)   # 16  (was wrongly shown as 50//3=16 before)

EMERGENCY_TAGS = {
    "hospital":     {"amenity": "hospital"},
    "police":       {"amenity": "police"},
    "fire_station": {"amenity": "fire_station"},
    "clinic":       {"amenity": "clinic"},
    "doctors":      {"amenity": "doctors"},
}

# Valid optimization weight keys used by NetworkX / OSMnx edge attributes
VALID_WEIGHTS = {"travel_time", "length"}

ICONS = {
    "hospital":     ("🏥", "red"),
    "police":       ("🚔", "blue"),
    "fire_station": ("🚒", "orange"),
    "clinic":       ("🏥", "darkred"),
    "doctors":      ("🏥", "lightred"),
}


# ── Data loaders (cached so they only run once per session) ────────────────────

@st.cache_resource(show_spinner=False)
def load_graph():
    """Load the pre-downloaded Mumbai road network from disk."""
    return ox.load_graphml(GRAPH_PATH)


@st.cache_data(show_spinner=False)
def load_all_facilities():
    """Load the pre-downloaded emergency facilities from disk."""
    with open(FACILITIES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


# ── Utility functions ──────────────────────────────────────────────────────────

def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def filter_facilities(all_facilities, selected_types, user_lat, user_lon, radius_m):
    """
    From the full pre-loaded list, keep only:
      • the selected facility types
      • within radius_m metres (straight-line) of the user
    Then attach straight-line distance and sort by it.
    """
    # FIX #5: single clean conversion from metres → km, no double-conversion confusion
    radius_km = radius_m / 1000.0
    results = []
    for fac in all_facilities:
        if fac["type"] not in selected_types:
            continue
        dist = haversine_km(user_lat, user_lon, fac["lat"], fac["lon"])
        if dist <= radius_km:
            results.append({**fac, "dist_km": round(dist, 3)})
    results.sort(key=lambda x: x["dist_km"])
    return results


def find_nearest_node(G, lat, lon):
    return ox.distance.nearest_nodes(G, X=lon, Y=lat)


def compute_route(G, origin_lat, origin_lon, dest_lat, dest_lon, weight="travel_time"):
    """
    Compute the shortest path between two lat/lon points using Dijkstra.

    FIX #1: Guard against missing edge attributes by defaulting travel_time
             and length to 0 rather than silently producing inf.
    FIX #2: Only catch specific, expected exceptions; log unexpected ones so
             they are visible in the console rather than silently swallowed.
    FIX #6: Return separate dist_km and time_min computed independently so
             the displayed road distance always belongs to the best-time
             facility (and vice-versa) — no cross-contamination.
    """
    # Safety fallback: use 'length' if an unrecognised weight key is passed
    if weight not in VALID_WEIGHTS:
        logging.warning("compute_route: unknown weight '%s', falling back to 'length'", weight)
        weight = "length"

    try:
        orig_node = find_nearest_node(G, origin_lat, origin_lon)
        dest_node = find_nearest_node(G, dest_lat, dest_lon)

        if orig_node == dest_node:
            return [], 0.0, 0.0

        route_nodes = nx.shortest_path(G, orig_node, dest_node, weight=weight)

        total_length_m = 0.0
        total_time_s   = 0.0

        for u, v in zip(route_nodes[:-1], route_nodes[1:]):
            edge_data = G.get_edge_data(u, v)
            if edge_data is None:
                continue
            # OSMnx multigraphs store parallel edges as {0: {...}, 1: {...}, …}
            edges = edge_data.values() if isinstance(edge_data, dict) else [edge_data]
            # FIX #1: default missing attributes to 0 so partial edges don't
            # produce inf and silently break routing
            best = min(edges, key=lambda d: d.get(weight, float("inf")))
            total_length_m += best.get("length", 0.0)
            total_time_s   += best.get("travel_time", 0.0)

        raw_time_min       = total_time_s / 60.0
        realistic_time_min = raw_time_min * MUMBAI_CONGESTION_FACTOR
        dist_km            = total_length_m / 1000.0

        return route_nodes, dist_km, realistic_time_min

    except nx.NetworkXNoPath:
        # Expected: no road path exists between the two nodes
        return None, float("inf"), float("inf")
    except nx.NodeNotFound:
        # Expected: node id not present in graph (stale data edge case)
        return None, float("inf"), float("inf")
    except Exception as exc:
        # FIX #2: Log unexpected errors instead of silently discarding them
        logging.error("compute_route: unexpected error for (%s,%s)→(%s,%s): %s",
                      origin_lat, origin_lon, dest_lat, dest_lon, exc)
        return None, float("inf"), float("inf")


def route_to_coordinates(G, route_nodes):
    return [(G.nodes[n]["y"], G.nodes[n]["x"]) for n in route_nodes]


def compute_center_zoom(bound_lats, bound_lons):
    """Compute map center + zoom from bounding lats/lons.
    Passed directly to st_folium so the view is correct at render time,
    without relying on fit_bounds JS (which is unreliable on re-renders)."""
    min_lat, max_lat = min(bound_lats), max(bound_lats)
    min_lon, max_lon = min(bound_lons), max(bound_lons)
    center = ((min_lat + max_lat) / 2, (min_lon + max_lon) / 2)
    span = max(max_lat - min_lat, max_lon - min_lon)
    if span < 0.005:   zoom = 16
    elif span < 0.01:  zoom = 15
    elif span < 0.02:  zoom = 14
    elif span < 0.05:  zoom = 13
    elif span < 0.1:   zoom = 12
    elif span < 0.2:   zoom = 11
    elif span < 0.5:   zoom = 10
    else:              zoom = 9
    return center, zoom


def build_map(user_lat, user_lon, facilities, route_coords, nearest_facility):
    m = folium.Map(
        location=[user_lat, user_lon],
        zoom_start=14,
        tiles="CartoDB dark_matter",
        prefer_canvas=True,
    )

    folium.Marker(
        location=[user_lat, user_lon],
        popup=folium.Popup("<b>📍 Your Location</b>", max_width=200),
        tooltip="You are here",
        icon=folium.Icon(color="green", icon="user", prefix="fa"),
    ).add_to(m)

    folium.Circle(
        location=[user_lat, user_lon],
        radius=80,
        color="#2ec4b6",
        fill=True,
        fill_opacity=0.15,
    ).add_to(m)

    bound_lats = [user_lat]
    bound_lons = [user_lon]

    for fac in facilities:
        _, color = ICONS.get(fac["type"], ("🏥", "red"))
        is_nearest = nearest_facility is not None and fac["osm_id"] == nearest_facility["osm_id"]
        marker_color = "red" if is_nearest else color
        icon_name    = "star" if is_nearest else "plus"

        popup_html = f"""
        <div style='font-family:sans-serif;min-width:160px'>
            <b style='font-size:14px'>{fac['name']}</b><br>
            <span style='color:#666;font-size:12px'>{fac['type'].replace('_', ' ').upper()}</span><br>
            <hr style='margin:4px 0'>
            📏 {fac['dist_km']:.2f} km (straight line)<br>
            {"🏆 <b>NEAREST (road route)</b>" if is_nearest else ""}
        </div>"""

        folium.Marker(
            location=[fac["lat"], fac["lon"]],
            popup=folium.Popup(popup_html, max_width=220),
            tooltip=f"{'★ ' if is_nearest else ''}{fac['name']} ({fac['dist_km']:.2f} km)",
            icon=folium.Icon(color=marker_color, icon=icon_name, prefix="fa"),
        ).add_to(m)
        bound_lats.append(fac["lat"])
        bound_lons.append(fac["lon"])

    if route_coords and len(route_coords) > 1:
        folium.PolyLine(
            locations=route_coords,
            weight=4,
            color="#e63946",
            opacity=0.85,
            tooltip="Optimal Route",
        ).add_to(m)

        step = max(1, len(route_coords) // 8)
        for i in range(step, len(route_coords) - 1, step):
            folium.RegularPolygonMarker(
                location=route_coords[i],
                number_of_sides=3,
                radius=5,
                color="#e63946",
                fill=True,
                fill_color="#e63946",
                fill_opacity=0.8,
            ).add_to(m)

    center, zoom = compute_center_zoom(bound_lats, bound_lons)
    return m, center, zoom


# ── Sidebar ────────────────────────────────────────────────────────────────────

def inject_gps_component():
    """
    Inject a tiny JS snippet that redirects with GPS coords in the query string.

    FIX #4: Clear request_gps flag BEFORE injecting the component so the flag
    is already False on the next rerun, avoiding a race where the flag is read
    True again before the GPS redirect arrives.
    """
    if st.session_state.get("request_gps"):
        st.session_state["request_gps"] = False   # clear BEFORE injection
        st.components.v1.html("""
        <script>
        if (navigator.geolocation) {
            navigator.geolocation.getCurrentPosition(function(pos) {
                const url = new URL(window.location.href);
                url.searchParams.set('gps_lat', pos.coords.latitude);
                url.searchParams.set('gps_lon', pos.coords.longitude);
                window.location.href = url.toString();
            });
        }
        </script>
        <p style="font-family:monospace;font-size:11px;color:#888">Requesting GPS…</p>
        """, height=40)

    params = st.query_params
    if "gps_lat" in params and "gps_lon" in params:
        try:
            st.session_state["gps_lat"] = float(params["gps_lat"])
            st.session_state["gps_lon"] = float(params["gps_lon"])
        except ValueError:
            pass


def render_sidebar():
    with st.sidebar:
        st.markdown("""
        <div style='text-align:center;padding:16px 0 8px'>
            <div style='font-family:"Barlow Condensed",sans-serif;font-size:28px;
                        font-weight:700;color:#e63946;letter-spacing:0.1em'>
                🚨 ERS
            </div>
            <div style='font-family:"Share Tech Mono",monospace;font-size:11px;
                        color:#8b949e;letter-spacing:0.15em'>
                EMERGENCY RESPONSE SYSTEM
            </div>
        </div>
        <hr style='border-color:#30363d;margin:8px 0 16px'>
        """, unsafe_allow_html=True)

        st.markdown('<div class="section-title">📍 Your Location</div>', unsafe_allow_html=True)
        use_manual = st.checkbox("Enter location manually", value=True)

        lat, lon = None, None
        if use_manual:
            lat = st.number_input("Latitude",  value=19.1220, format="%.6f", step=0.0001)
            lon = st.number_input("Longitude", value=72.8320, format="%.6f", step=0.0001)
        else:
            st.markdown(
                '<div class="info-banner">⚡ Click <b>Detect My Location</b> — '
                'your browser will ask for GPS permission.</div>',
                unsafe_allow_html=True,
            )
            if st.button("📡 Detect My Location (GPS)"):
                st.session_state["request_gps"] = True

            if "gps_lat" in st.session_state and "gps_lon" in st.session_state:
                lat = st.session_state["gps_lat"]
                lon = st.session_state["gps_lon"]
                st.markdown(
                    f'<div class="success-banner">✅ GPS locked: {lat:.5f}, {lon:.5f}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    '<div class="info-banner">ℹ️ No GPS yet — using Mumbai default.</div>',
                    unsafe_allow_html=True,
                )
                lat, lon = 19.0760, 72.8777

        st.markdown('<div class="section-title">🏥 Facility Types</div>', unsafe_allow_html=True)
        selected_types = st.multiselect(
            "Search for",
            options=list(EMERGENCY_TAGS.keys()),
            default=["hospital", "police", "fire_station"],
            format_func=lambda x: x.replace("_", " ").title(),
            label_visibility="collapsed",
        )

        st.markdown('<div class="section-title">⚙️ Route Optimization</div>', unsafe_allow_html=True)
        optimize_by = st.radio(
            "Optimize by",
            options=["travel_time", "length"],
            format_func=lambda x: "⏱ Fastest (travel time)" if x == "travel_time" else "📏 Shortest (distance)",
            label_visibility="collapsed",
        )

        st.markdown('<div class="section-title">🔭 Search Radius</div>', unsafe_allow_html=True)
        # FIX #5: renamed to search_radius_km to avoid any confusion with the
        # internal radius_km variable inside filter_facilities
        search_radius_km = st.slider("Radius (km)", min_value=1, max_value=10, value=3, step=1)

        st.markdown("<br>", unsafe_allow_html=True)
        run = st.button("🚨 FIND NEAREST EMERGENCY CENTER")

        with st.expander("ℹ️ How it works"):
            st.markdown(f"""
**Pre-downloaded data** — road network and all facilities are loaded from
local files (`data/`) so there are zero live API calls during use.

**Dijkstra** finds shortest/fastest path via NetworkX.

**Travel time** = road length / speed limit × **{MUMBAI_CONGESTION_FACTOR}× congestion factor**
reflecting Mumbai's real ~10–15 kph average city speed.

Run `python download_map_data.py` once to refresh the local data.
            """)

    return {
        "lat": lat,
        "lon": lon,
        "selected_types": selected_types,
        "optimize_by": optimize_by,
        # FIX #5: single clean conversion here; filter_facilities receives metres
        "radius_m": search_radius_km * 1000,
        "run": run,
    }


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    inject_gps_component()

    st.markdown("""
    <div style='display:flex;align-items:center;gap:14px;margin-bottom:4px'>
        <div style='width:12px;height:12px;background:#e63946;border-radius:50%;
                    animation:pulse 1.5s infinite;flex-shrink:0'></div>
        <h1 style='margin:0;font-family:"Barlow Condensed",sans-serif;
                   font-size:36px;font-weight:700;letter-spacing:0.08em;color:#f0f6fc'>
            REAL-TIME EMERGENCY RESPONSE SYSTEM
        </h1>
    </div>
    <div style='font-family:"Share Tech Mono",monospace;font-size:12px;color:#8b949e;
                margin-bottom:20px;letter-spacing:0.08em'>
        LOCAL OSM DATA  •  DIJKSTRA ROUTING  •  REAL ROAD NETWORK  •  OFFLINE READY
    </div>
    """, unsafe_allow_html=True)

    # ── Guard: check data files exist ──────────────────────────────────────────
    if not os.path.exists(GRAPH_PATH) or not os.path.exists(FACILITIES_PATH):
        st.error(
            "**Local map data not found.**\n\n"
            "Please run the one-time download script first:\n"
            "```\npython download_map_data.py\n```\n\n"
            f"Expected files:\n- `{GRAPH_PATH}`\n- `{FACILITIES_PATH}`"
        )
        return

    config = render_sidebar()
    lat = config["lat"]
    lon = config["lon"]

    if lat is None or lon is None:
        st.info("Set your location in the sidebar to begin.")
        return

    st.markdown(
        f'<div class="info-banner">📍 Location: <b>{lat:.5f}, {lon:.5f}</b></div>',
        unsafe_allow_html=True,
    )

    if config["run"]:
        st.session_state["last_config"] = config
        st.session_state["run_triggered"] = True

    # ── Base map (before button is pressed) ────────────────────────────────────
    if not st.session_state.get("run_triggered"):
        base_map = folium.Map(location=[lat, lon], zoom_start=14, tiles="CartoDB dark_matter")
        folium.Marker(
            [lat, lon],
            tooltip="Your location",
            icon=folium.Icon(color="green", icon="user", prefix="fa"),
        ).add_to(base_map)
        st_folium(base_map, use_container_width=True, height=600,
                  returned_objects=[], key="base_map")
        st.markdown(
            '<div class="alert-banner">⚡ Press <b>FIND NEAREST EMERGENCY CENTER</b> '
            'in the sidebar to compute the route.</div>',
            unsafe_allow_html=True,
        )
        return

    cfg   = st.session_state.get("last_config", config)
    lat   = cfg["lat"]
    lon   = cfg["lon"]
    types = cfg["selected_types"]
    opt   = cfg["optimize_by"]
    r_m   = cfg["radius_m"]

    if not types:
        st.warning("Select at least one facility type in the sidebar.")
        return

    # FIX #3: guard against an unexpected opt value before it reaches sort_key
    if opt not in VALID_WEIGHTS:
        st.error(f"Unknown optimization mode '{opt}'. Expected one of {VALID_WEIGHTS}.")
        return

    types_key = ",".join(sorted(types))

    # ── Load pre-downloaded data (instant — from cache after first load) ────────
    with st.spinner("Loading road network from disk…"):
        try:
            G = load_graph()
        except Exception as e:
            st.error(f"Failed to load graph: {e}")
            return

    with st.spinner("Filtering facilities…"):
        try:
            all_facilities_raw = load_all_facilities()
            facilities = filter_facilities(all_facilities_raw, types, lat, lon, r_m)
        except Exception as e:
            st.error(f"Failed to load facilities: {e}")
            return

    if not facilities:
        st.warning("No emergency facilities found in this radius. Try increasing the search radius.")
        return

    # ── Dijkstra routing ───────────────────────────────────────────────────────
    best_facility = None
    best_route    = None
    # FIX #6: track the metric used for selection separately from displayed values
    best_metric   = float("inf")
    # These are the values that belong to the selected best facility
    best_dist_km  = float("inf")
    best_time_min = float("inf")
    all_routes    = []

    with st.spinner("🔀 Computing shortest paths (Dijkstra)…"):
        for fac in facilities[:10]:
            route_nodes, d_km, t_min = compute_route(
                G, lat, lon, fac["lat"], fac["lon"], weight=opt
            )
            # FIX #6: derive the comparison metric from the current iteration only
            metric = t_min if opt == "travel_time" else d_km

            all_routes.append({
                "facility":    fac,
                "route_nodes": route_nodes,
                "dist_km":     d_km,
                "time_min":    t_min,
            })

            if route_nodes is not None and metric < best_metric:
                best_metric   = metric          # update the guard correctly
                best_facility = fac
                best_route    = route_nodes
                best_dist_km  = d_km            # always the best facility's actual distance
                best_time_min = t_min           # always the best facility's actual time

    route_coords = route_to_coordinates(G, best_route) if best_route else []

    # ── Map ────────────────────────────────────────────────────────────────────
    st.markdown('<div class="section-title">🗺️ LIVE ROAD MAP</div>', unsafe_allow_html=True)
    m, map_center, map_zoom = build_map(lat, lon, facilities[:20], route_coords, best_facility)

    map_key = f"result_{lat:.6f}_{lon:.6f}_{types_key}_{opt}_{r_m}"
    st_folium(m, use_container_width=True, height=600, returned_objects=[],
              center=map_center, zoom=map_zoom, key=map_key)

    # ── Stats panels ───────────────────────────────────────────────────────────
    col_info, col_stats = st.columns([1, 1], gap="medium")

    with col_info:
        if best_facility:
            st.markdown('<div class="section-title">🎯 NEAREST FACILITY</div>', unsafe_allow_html=True)
            icon, _ = ICONS.get(best_facility["type"], ("🏥", "red"))
            st.markdown(f"""
            <div class="metric-card">
                <div style='font-size:24px'>{icon}</div>
                <div style='font-family:"Barlow Condensed",sans-serif;font-size:20px;
                            font-weight:700;color:#f0f6fc;margin:4px 0'>
                    {best_facility['name']}
                </div>
                <div style='font-family:"Share Tech Mono",monospace;font-size:11px;color:#8b949e'>
                    {best_facility['type'].replace('_', ' ').upper()}
                </div>
            </div>
            """, unsafe_allow_html=True)

            c1, c2 = st.columns(2)
            with c1:
                st.markdown(f"""
                <div class="metric-card">
                    <div class="metric-label">Road Distance</div>
                    <div class="metric-value">{best_dist_km:.2f}<span class="metric-unit"> km</span></div>
                </div>""", unsafe_allow_html=True)
            with c2:
                whole_min = math.ceil(best_time_min)
                st.markdown(f"""
                <div class="metric-card">
                    <div class="metric-label">Travel Time (w/ traffic)</div>
                    <div class="metric-value">{whole_min}<span class="metric-unit"> min</span></div>
                </div>""", unsafe_allow_html=True)

    with col_stats:
        if best_facility:
            st.markdown('<div class="section-title">📊 GRAPH STATS</div>', unsafe_allow_html=True)
            graph_stats = {
                "Nodes":          f"{G.number_of_nodes():,}",
                "Edges":          f"{G.number_of_edges():,}",
                "Route nodes":    f"{len(best_route):,}" if best_route else "—",
                "Optimization":   "Time" if opt == "travel_time" else "Distance",
                "Traffic factor": f"{MUMBAI_CONGESTION_FACTOR}×",
                "Data source":    "Local (pre-downloaded)",
            }
            for k, v in graph_stats.items():
                st.markdown(f"""
                <div style='display:flex;justify-content:space-between;padding:6px 0;
                            border-bottom:1px solid #21262d;font-size:13px'>
                    <span style='color:#8b949e;font-family:"Share Tech Mono",monospace'>{k}</span>
                    <span style='color:#c9d1d9;font-weight:500'>{v}</span>
                </div>""", unsafe_allow_html=True)

    # ── Nearby facilities list ─────────────────────────────────────────────────
    st.markdown('<div class="section-title">📋 NEARBY FACILITIES</div>', unsafe_allow_html=True)
    # FIX #3: opt is guaranteed valid here (checked above), so sort_key is always correct
    sort_key = "time_min" if opt == "travel_time" else "dist_km"
    cols = st.columns(2)
    for i, r in enumerate(sorted(all_routes, key=lambda x: x[sort_key])[:8]):
        fac = r["facility"]
        icon, _ = ICONS.get(fac["type"], ("🏥", "red"))
        is_best = best_facility and fac["osm_id"] == best_facility["osm_id"]
        border  = "border-left: 3px solid #e63946;" if is_best else ""
        time_s  = f"{math.ceil(r['time_min'])} min" if r["time_min"] != float("inf") else "unreachable"
        dist_s  = f"{r['dist_km']:.2f} km"          if r["dist_km"]  != float("inf") else "—"

        with cols[i % 2]:
            st.markdown(f"""
            <div class="facility-item" style='{border}'>
                <div>
                    <span style='margin-right:6px'>{icon}</span>
                    <span class='facility-name'>{fac['name'][:28]}</span>
                    <div class='facility-dist'>{fac['type'].replace('_', ' ').upper()}</div>
                </div>
                <div style='text-align:right'>
                    <div class='facility-dist' style='color:#2ec4b6'>{time_s}</div>
                    <div class='facility-dist'>{dist_s}</div>
                </div>
            </div>""", unsafe_allow_html=True)

    with st.expander("🧮 Algorithm Details & Complexity"):
        # FIX #7: use the pre-computed constants so both places stay in sync
        st.markdown(f"""
### Data Source
Road network and facility locations are loaded from **local files** — no live API calls.
Refresh with: `python download_map_data.py`

### Dijkstra's Algorithm
| Metric | Value |
|--------|-------|
| Algorithm | Dijkstra (binary min-heap) |
| Time Complexity | **O((V + E) log V)** |
| Graph size | {G.number_of_nodes():,} nodes, {G.number_of_edges():,} edges |
| Facilities routed | {len(all_routes)} |

### Realistic Travel Time
```
raw_time (min)       = road_length / speed_limit_kph / 60
realistic_time (min) = raw_time × {MUMBAI_CONGESTION_FACTOR}  →  ~{EFFECTIVE_SPEED_LOW}–{EFFECTIVE_SPEED_HIGH} kph effective
```
        """)


if __name__ == "__main__":
    main()
