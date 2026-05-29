import rasterio
import numpy as np
import math
import json
import csv
import folium
from folium.plugins import HeatMap
from shapely.geometry import Point, shape, Polygon as ShapelyPolygon
from shapely.ops import unary_union

TIF_PATH     = r"C:\Users\Dell\Desktop\china_shops_archive\pol_ppp_2020_1km.tif"
GEOJSON_PATH = r"C:\Users\Dell\Desktop\china_shops_archive\wojewodztwa.geojson"
CSV_OUT      = r"C:\Users\Dell\Desktop\china_shops_archive\bottomup_hex_grid.csv"
HTML_OUT     = r"C:\Users\Dell\Desktop\china_shops_archive\bottomup_hex_map.html"
CRM = {'Е›lД…skie', 'maЕ‚opolskie', 'podkarpackie', 'Е›wiД™tokrzyskie', 'opolskie'}

# Mathematically consistent hierarchy: ratio = sqrt(7) between levels
# 7 L2 hexes = 1 L1 hex = exactly covers parent area
SQRT7 = math.sqrt(7)
L2_STEP = 12.0
L1_STEP = L2_STEP * SQRT7   # в‰€ 31.75 km
L0_STEP = L2_STEP * 7       # в‰€ 84.00 km

# API search radii = step / sqrt(3)
L2_R = L2_STEP / math.sqrt(3)   # в‰€ 6.93 km
L3_STEP = L2_STEP / SQRT7       # в‰€ 4.536 km (finer than L2)
L3_R = L3_STEP / math.sqrt(3)   # в‰€ 2.618 km
L1_R = L1_STEP / math.sqrt(3)   # в‰€ 18.33 km
L0_R = L0_STEP / math.sqrt(3)   # в‰€ 48.50 km (в‰€ 50km Places API max)

# Density threshold to KEEP a hex (not merge up) вЂ” ppl/kmВІ
# If density >= threshold в†’ keep at this level (don’t merge into larger)
DENSITY_KEEP_L3 = 3000.0  # keep as L3 if extremely dense
DENSITY_KEEP_L2 = 1200.0  # keep as L2 if very dense
DENSITY_KEEP_L1 = 500.0    # keep as L1 if moderately dense
# Below DENSITY_KEEP_L1 в†’ merge to L0 (large, cheap)
MIN_DENSITY_ACTIVE = 0.0   # below this в†’ inactive (rural, no shops)

PRICE = 0.032
KEYWORDS = 3

# в”Ђв”Ђ Load data в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ
print("Loading raster...")
with rasterio.open(TIF_PATH) as src:
    raster = src.read(1).astype(np.float32)
    nodata = src.nodata
    bounds = src.bounds
    height, width = raster.shape
raster[raster == nodata] = 0
raster[raster < 0] = 0
lat_min, lat_max = bounds.bottom, bounds.top
lng_min, lng_max = bounds.left, bounds.right

print("Loading GeoJSON...")
with open(GEOJSON_PATH, encoding='utf-8') as f:
    features = json.load(f)['features']
poland = unary_union([shape(f['geometry']) for f in features])

def find_voiv(lat, lng):
    pt = Point(lng, lat)
    for f in features:
        try:
            if shape(f['geometry']).contains(pt):
                return f['properties'].get('nazwa', 'unknown')
        except: pass
    return 'outside'

def hex_area_km2(step):
    R = step / math.sqrt(3)
    return 3 * math.sqrt(3) / 2 * R * R

def get_pop_density(lat, lng, step):
    """Get population density (ppl/kmВІ) for hex centered at lat/lng."""
    radius_deg = (step / 2) / 111.0
    row_c = int((lat_max - lat) / (lat_max - lat_min) * height)
    col_c = int((lng - lng_min) / (lng_max - lng_min) * width)
    r_row = int(radius_deg / (lat_max - lat_min) * height)
    r_col = int(radius_deg / (lng_max - lng_min) * width)
    pop = float(raster[max(0,row_c-r_row):min(height,row_c+r_row),
                        max(0,col_c-r_col):min(width,col_c+r_col)].sum())
    area = hex_area_km2(step)
    return pop, pop / area

def poland_overlap(lat, lng, step):
    R = step / math.sqrt(3)
    r_lat = R / 111.0
    r_lng = R / (111.0 * math.cos(math.radians(lat)))
    verts = [(lng + r_lng * math.cos(math.radians(30 + 60*i)),
              lat + r_lat * math.sin(math.radians(30 + 60*i))) for i in range(6)]
    try:
        poly = ShapelyPolygon(verts)
        return poland.intersection(poly).area / poly.area
    except: return 0.0

def generate_grid(step):
    """Generate hex centers covering Poland."""
    step_lat = step / 111.0
    step_lng = step / 68.0
    centers = []
    row_i = 0
    lat = lat_min + step_lat / 2
    while lat < lat_max + step_lat:
        offset = (step_lng / 2) if (row_i % 2 == 1) else 0
        lng = lng_min + offset
        while lng < lng_max + step_lng:
            # Quick check: roughly within Poland bounds
            if 48.5 < lat < 55.5 and 13.5 < lng < 25.0:
                centers.append((round(lat, 5), round(lng, 5)))
            lng += step_lng
        lat += step_lat * 0.866
        row_i += 1
    return centers

def l3_center_for_l2(lat, lng):
    """Find the L3 parent center for a given L2 hex."""
    # Snap to nearest L3 grid point
    step_lat_l3 = L3_STEP / 111.0
    step_lng_l3 = L3_STEP / 68.0
    row = round((lat - lat_min) / (step_lat_l3 * 0.866))
    offset = (step_lng_l3 / 2) if (int(row) % 2 == 1) else 0
    col = round((lng - offset - lng_min) / step_lng_l3)
    parent_lat = lat_min + row * step_lat_l3 * 0.866 + step_lat_l3 / 2
    parent_lng = lng_min + col * step_lng_l3 + offset
    return round(parent_lat, 5), round(parent_lng, 5)

def l1_center_for_l2(lat, lng):
    """Find the L1 parent center for a given L2 hex."""
    # Snap to nearest L1 grid point
    step_lat_l1 = L1_STEP / 111.0
    step_lng_l1 = L1_STEP / 68.0
    row = round((lat - lat_min) / (step_lat_l1 * 0.866))
    offset = (step_lng_l1 / 2) if (int(row) % 2 == 1) else 0
    col = round((lng - offset - lng_min) / step_lng_l1)
    parent_lat = lat_min + row * step_lat_l1 * 0.866 + step_lat_l1 / 2
    parent_lng = lng_min + col * step_lng_l1 + offset
    return round(parent_lat, 5), round(parent_lng, 5)

def l0_center_for_l1(lat, lng):
    step_lat_l0 = L0_STEP / 111.0
    step_lng_l0 = L0_STEP / 68.0
    row = round((lat - lat_min) / (step_lat_l0 * 0.866))
    offset = (step_lng_l0 / 2) if (int(row) % 2 == 1) else 0
    col = round((lng - offset - lng_min) / step_lng_l0)
    parent_lat = lat_min + row * step_lat_l0 * 0.866 + step_lat_l0 / 2
    parent_lng = lng_min + col * step_lng_l0 + offset
    return round(parent_lat, 5), round(parent_lng, 5)

# в”Ђв”Ђ Step 1: Generate all L2 hexes and compute density в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ
print(f"\nGenerating L2 grid (step={L2_STEP:.1f}km, R={L2_R:.1f}km)...")
l2_centers = generate_grid(L2_STEP)
print(f"  L2 candidates: {len(l2_centers)}")

l2_hexes = {}  # (lat,lng) -> {pop, density, overlap, voiv}
for i, (lat, lng) in enumerate(l2_centers):
    if i % 500 == 0: print(f"  {i}/{len(l2_centers)}...", end='\r')
    overlap = poland_overlap(lat, lng, L2_STEP)
    if overlap < 0.05: continue
    pop, density = get_pop_density(lat, lng, L2_STEP)
    pop_norm = pop / overlap if overlap > 0 else 0
    density_norm = pop_norm / hex_area_km2(L2_STEP)
    if density_norm < MIN_DENSITY_ACTIVE: continue  # inactive, skip entirely
    l2_hexes[(lat, lng)] = {
        'pop': pop, 'pop_norm': pop_norm, 'density': density_norm,
        'overlap': overlap, 'voiv': find_voiv(lat, lng)
    }

print(f”\n  Active L2 hexes: {len(l2_hexes)}”)

# в”Ђв”Ђ Step 1b: Group L2 by L3 parent, decide split в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ
print(f”\nGrouping L2->L3 (step={L3_STEP:.1f}km, R={L3_R:.1f}km)...”)
l3_groups = {}  # l3_center -> list of l2 hexes
for (lat, lng), data in l2_hexes.items():
    l3_center = l3_center_for_l2(lat, lng)
    if l3_center not in l3_groups:
        l3_groups[l3_center] = []
    l3_groups[l3_center].append({'lat': lat, 'lng': lng, **data})

l2_remaining = {}  # l2 hexes that didn't get split to L3
kept_l3 = 0
for l3_center, l2_children in l3_groups.items():
    max_density = max(c['density'] for c in l2_children)
    if max_density >= DENSITY_KEEP_L3:
        # Keep ALL children as L2 (don't split further)
        for c in l2_children:
            key = (c['lat'], c['lng'])
            l2_remaining[key] = c
    else:
        # Merge L2 children to single L3 hex
        l3_lat, l3_lng = l3_center
        l3_pop = sum(c['pop_norm'] for c in l2_children)
        l3_area = hex_area_km2(L3_STEP)
        l3_density = l3_pop / l3_area
        l3_overlap = min(1.0, sum(c['overlap'] for c in l2_children) / 7)
        l3_voiv = l2_children[0]['voiv'] if l2_children else 'outside'
        final_hexes.append({
            'lat': l3_lat, 'lng': l3_lng, 'level': 3,
            'step_km': round(L3_STEP, 1), 'r_api_km': round(L3_R, 1),
            'pop': round(l3_pop), 'pop_norm': round(l3_pop),
            'density': round(l3_density, 1), 'overlap': round(l3_overlap, 3),
            'voiv': l3_voiv, 'is_crm': l3_voiv in CRM
        })
        kept_l3 += 1

print(f”  Kept as L2: {len(l2_remaining)}”)
print(f”  Merged to L3: {kept_l3}”)

# в”Ђв”Ђ Step 2: Group remaining L2 by L1 parent, decide merge в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ
print(f”\nGrouping L2->L1 (step={L1_STEP:.1f}km, R={L1_R:.1f}km)...”)
l1_groups = {}  # l1_center -> list of l2 hexes
for (lat, lng), data in l2_remaining.items():
    l1_center = l1_center_for_l2(lat, lng)
    if l1_center not in l1_groups:
        l1_groups[l1_center] = []
    l1_groups[l1_center].append({'lat': lat, 'lng': lng, **data})

final_hexes = []
l1_remaining = {}  # l1 hexes that couldn't merge to L0

for l1_center, children in l1_groups.items():
    max_density = max(c['density'] for c in children)

    if max_density >= DENSITY_KEEP_L2:
        # Keep ALL children as L2
        for c in children:
            final_hexes.append({
                'lat': c['lat'], 'lng': c['lng'], 'level': 2,
                'step_km': L2_STEP, 'r_api_km': round(L2_R, 1),
                'pop': round(c['pop']), 'pop_norm': round(c['pop_norm']),
                'density': round(c['density'], 1), 'overlap': round(c['overlap'], 3),
                'voiv': c['voiv'], 'is_crm': c['voiv'] in CRM
            })
    else:
        # Can potentially merge to L1 вЂ” store for next grouping
        l1_pop = sum(c['pop_norm'] for c in children)
        l1_area = hex_area_km2(L1_STEP)
        l1_density = l1_pop / l1_area
        l1_overlap = min(1.0, sum(c['overlap'] for c in children) / 7)
        l1_voiv = children[0]['voiv'] if children else 'outside'
        l1_remaining[l1_center] = {
            'pop': l1_pop, 'density': l1_density,
            'overlap': l1_overlap, 'voiv': l1_voiv,
            'max_child_density': max_density
        }

print(f"  Kept as L2: {len([h for h in final_hexes if h['level']==2])}")
print(f"  L1 candidates: {len(l1_remaining)}")

# в”Ђв”Ђ Step 3: Group L1 by L0 parent, decide merge в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ
print(f"\nGrouping L1->L0 (step={L0_STEP:.1f}km, R={L0_R:.1f}km)...")
l0_groups = {}
for l1_center, data in l1_remaining.items():
    l0_center = l0_center_for_l1(*l1_center)
    if l0_center not in l0_groups:
        l0_groups[l0_center] = []
    l0_groups[l0_center].append({'lat': l1_center[0], 'lng': l1_center[1], **data})

for l0_center, l1_children in l0_groups.items():
    max_density = max(c['max_child_density'] for c in l1_children)

    if max_density >= DENSITY_KEEP_L1:
        # Keep as L1
        for c in l1_children:
            final_hexes.append({
                'lat': c['lat'], 'lng': c['lng'], 'level': 1,
                'step_km': round(L1_STEP, 1), 'r_api_km': round(L1_R, 1),
                'pop': round(c['pop']), 'pop_norm': round(c['pop']),
                'density': round(c['density'], 1), 'overlap': round(c['overlap'], 3),
                'voiv': c['voiv'], 'is_crm': c['voiv'] in CRM
            })
    else:
        # Merge to L0
        l0_lat, l0_lng = l0_center
        l0_pop = sum(c['pop'] for c in l1_children)
        l0_area = hex_area_km2(L0_STEP)
        l0_density = l0_pop / l0_area
        l0_overlap = min(1.0, sum(c['overlap'] for c in l1_children) / 7)
        l0_voiv = find_voiv(l0_lat, l0_lng)
        final_hexes.append({
            'lat': l0_lat, 'lng': l0_lng, 'level': 0,
            'step_km': round(L0_STEP, 1), 'r_api_km': round(L0_R, 1),
            'pop': round(l0_pop), 'pop_norm': round(l0_pop),
            'density': round(l0_density, 1), 'overlap': round(l0_overlap, 3),
            'voiv': l0_voiv, 'is_crm': l0_voiv in CRM
        })

# в”Ђв”Ђ Stats в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ
crm = [h for h in final_hexes if h['is_crm']]
by_level = {}
for h in crm:
    by_level[h['level']] = by_level.get(h['level'], 0) + 1

print(f"\n{'='*50}")
print(f"FINAL HEXES: {len(final_hexes)} total")
# Calculate ALL hexes by level
all_by_level = {}
for h in final_hexes:
    all_by_level[h['level']] = all_by_level.get(h['level'], 0) + 1
print(f"ALL Poland hexes: L0={all_by_level.get(0,0)}, L1={all_by_level.get(1,0)}, L2={all_by_level.get(2,0)}, L3={all_by_level.get(3,0)}")
print(f"CRM hexes: {len(crm)} (L0={by_level.get(0,0)}, L1={by_level.get(1,0)}, L2={by_level.get(2,0)}, L3={by_level.get(3,0)})")
print(f"CRM requests: {len(crm)*KEYWORDS}")
print(f"CRM cost: ${len(crm)*KEYWORDS*PRICE:.2f}")
print(f"ALL Poland cost: ${len(final_hexes)*KEYWORDS*PRICE:.2f}")
print(f"\nLevels: L2={L2_STEP}km R={L2_R:.1f}km | L1={L1_STEP:.1f}km R={L1_R:.1f}km | L0={L0_STEP:.0f}km R={L0_R:.1f}km")

# в”Ђв”Ђ Save CSV в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ
with open(CSV_OUT, 'w', newline='', encoding='utf-8') as f:
    writer = csv.DictWriter(f, fieldnames=['lat','lng','level','step_km','r_api_km','pop','pop_norm','density','overlap','voiv','is_crm'])
    writer.writeheader()
    writer.writerows(final_hexes)
print(f"CSV: {CSV_OUT}")

# в”Ђв”Ђ Map в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ
print("Building map...")

def hex_verts(lat, lng, r_km):
    r_lat = r_km / 111.0
    r_lng = r_km / (111.0 * math.cos(math.radians(lat)))
    v = [[lat + r_lat*math.sin(math.radians(30+60*i)),
          lng + r_lng*math.cos(math.radians(30+60*i))] for i in range(6)]
    v.append(v[0])
    return v

with rasterio.open(TIF_PATH) as src:
    d = src.read(1).astype(np.float32)
    d[d==src.nodata]=0; d[d<0]=0
step_h = 3
hpts = []
for row in range(0,height,step_h):
    for col in range(0,width,step_h):
        val = d[row,col]
        if val<1: continue
        hpts.append([lat_max-(row/height)*(lat_max-lat_min), lng_min+(col/width)*(lng_max-lng_min), float(val)])
lmax = np.percentile(np.log1p([p[2] for p in hpts]),99)
norm_pts = [[p[0],p[1],min(math.log1p(p[2])/lmax,1.0)] for p in hpts]

m = folium.Map(location=[52.0,19.5], zoom_start=6, tiles='CartoDB dark_matter')
HeatMap(norm_pts,radius=8,blur=12,max_zoom=12,min_opacity=0.3,
        gradient={'0.0':'#000033','0.2':'#0000ff','0.4':'#00ffff','0.6':'#00ff00','0.8':'#ffff00','1.0':'#ff0000'}).add_to(m)
with open(GEOJSON_PATH,encoding='utf-8') as f: gj=json.load(f)
folium.GeoJson(gj,style_function=lambda f:{'color':'#ffffff','weight':1,'fillOpacity':0,'dashArray':'4 4'},
    tooltip=folium.GeoJsonTooltip(fields=['nazwa'],aliases=['WojewГіdztwo:'])).add_to(m)

COLORS = {0:(‘#3b82f6’,’#1d4ed8’,0.15), 1:(‘#f59e0b’,’#d97706’,0.25), 2:(‘#ef4444’,’#dc2626’,0.40), 3:(‘#8b5cf6’,’#7c3aed’,0.50)}
NAMES  = {0:f’L0: {L0_STEP:.0f}km hex в†’ R={L0_R:.0f}km’, 1:f’L1: {L1_STEP:.0f}km hex в†’ R={L1_R:.0f}km’, 2:f’L2: {L2_STEP:.0f}km hex в†’ R={L2_R:.0f}km’, 3:f’L3: {L3_STEP:.1f}km hex в†’ R={L3_R:.1f}km’}
groups = {l: folium.FeatureGroup(name=NAMES[l], show=True) for l in range(4)}

for h in final_hexes:
    lvl = h['level']
    r_hex = h['step_km'] / math.sqrt(3)
    c,fc,fo = COLORS[lvl]
    bw = 2.5 if h['is_crm'] else 1.0
    bc = '#ffffff' if h['is_crm'] else c
    folium.Polygon(locations=hex_verts(h['lat'],h['lng'],r_hex),
        color=bc,weight=bw,fill=True,fill_color=fc,fill_opacity=fo,
        tooltip=f"L{lvl} {h['step_km']}km | {h['voiv']} | {h['density']:.0f}ppl/kmВІ{'в…' if h['is_crm'] else ''}"
    ).add_to(groups[lvl])

for g in groups.values(): g.add_to(m)
folium.LayerControl(collapsed=False).add_to(m)

stats = f"""<div style="position:fixed;bottom:20px;right:10px;background:rgba(0,0,0,.85);
color:white;padding:12px 16px;border-radius:8px;font-size:12px;z-index:1000;font-family:monospace;min-width:260px;">
<b>Bottom-up merge | ratio=в€љ7</b><br>
<span style="color:#94a3b8">L3-&gt;L2-&gt;L1-&gt;L0 РїРѕ РїР»РѕС‚РЅРѕСЃС‚Рё</span><br><br>
<span style="color:#888">ALL Poland hexes:</span><br>
<span style="color:#3b82f6">L0: {all_by_level.get(0,0)}</span> | <span style="color:#f59e0b">L1: {all_by_level.get(1,0)}</span> | <span style="color:#ef4444">L2: {all_by_level.get(2,0)}</span> | <span style="color:#8b5cf6">L3: {all_by_level.get(3,0)}</span><br><br>
<span style="color:#888">CRM hexes (5 voivs):</span><br>
<span style="color:#3b82f6">L0: {by_level.get(0,0)}</span> | <span style="color:#f59e0b">L1: {by_level.get(1,0)}</span> | <span style="color:#ef4444">L2: {by_level.get(2,0)}</span> | <span style="color:#8b5cf6">L3: {by_level.get(3,0)}</span><br><br>
РС‚РѕРіРѕ CRM: {len(crm)} Г— {KEYWORDS} = {len(crm)*KEYWORDS} Р·Р°РїСЂРѕСЃРѕРІ<br>
<b>РЎС‚РѕРёРјРѕСЃС‚СЊ: ${len(crm)*KEYWORDS*PRICE:.2f}</b></div>"""
m.get_root().html.add_child(folium.Element(stats))
m.save(HTML_OUT)
print(f"Map: {HTML_OUT}")

# Sensitivity sweep вЂ” shows cost at different threshold combinations
print("\n=== Sensitivity Analysis ===")
print(f"{'KEEP_L2':>8} {'KEEP_L1':>8} {'L0':>5} {'L1':>5} {'L2':>5} {'Total':>7} {'Cost$':>8}")

def sweep_merge(k2, k1):
    """Re-run merge with different thresholds, reusing l2_hexes data."""
    # Convert l2_hexes dict to list format
    l2_list = [{'lat': lat, 'lng': lng, **data} for (lat, lng), data in l2_hexes.items()]

    # Group L2 into L1 candidates
    l1_groups = {}
    for h in l2_list:
        key = (round(h['lat']/L1_STEP*111)*L1_STEP/111, round(h['lng']/L1_STEP*111/math.cos(math.radians(h['lat'])))*L1_STEP*111/math.cos(math.radians(h['lat']))/111)
        if key not in l1_groups: l1_groups[key] = []
        l1_groups[key].append(h)

    l1_hexes = []
    for (lat, lng), children in l1_groups.items():
        max_d = max(c['density'] for c in children)
        if max_d >= k2:
            for c in children:
                c['level'] = 2
            l1_hexes.extend(children)
        else:
            rep = max(children, key=lambda c: c['density'])
            l1_hexes.append({**rep, 'lat':lat,'lng':lng,'level':1,'step_km':L1_STEP,'density':max_d})

    # Group L1 into L0 candidates
    l0_groups = {}
    for h in l1_hexes:
        key = (round(h['lat']/L0_STEP*111)*L0_STEP/111, round(h['lng']/L0_STEP*111/math.cos(math.radians(h['lat'])))*L0_STEP*111/math.cos(math.radians(h['lat']))/111)
        if key not in l0_groups: l0_groups[key] = []
        l0_groups[key].append(h)

    result = []
    for (lat, lng), children in l0_groups.items():
        max_d = max(c['density'] for c in children)
        if max_d >= k1:
            for c in children:
                if 'level' not in c:
                    c['level'] = 1
            result.extend(children)
        else:
            rep = max(children, key=lambda c: c['density'])
            result.append({**rep, 'lat':lat,'lng':lng,'level':0,'step_km':L0_STEP,'density':max_d})

    crm_r = [h for h in result if h.get('voiv') in CRM]
    by_l = {0:0, 1:0, 2:0}
    for h in crm_r: by_l[h['level']] += 1
    return by_l[0], by_l[1], by_l[2], len(crm_r)

for k2 in [300, 500, 600, 800, 1000]:
    for k1 in [80, 150, 200, 300]:
        n0, n1, n2, tot = sweep_merge(k2, k1)
        cost = tot * KEYWORDS * PRICE
        print(f"{k2:>8} {k1:>8} {n0:>5} {n1:>5} {n2:>5} {tot:>7} {cost:>8.2f}")

