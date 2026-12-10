"""Zone map for the Meter grid tab. Shows the 5 zones as coloured shapes, with each zone's meters as dots inside it.

With no Google Maps API key it falls back to a Leaflet map with Esri dark tiles, so the page still works.
"""
import json
from geo import zone_polygons, zone_label_point, meter_points
from data_gen import meter_name

COLORS = {"green": "#1D9E75", "amber": "#EF9F27", "red": "#E24B4A"}
STATE = {"green": "healthy", "amber": "suspicious", "red": "alert"}


def build_zones(status, gap_row, n_zones, per_zone):
    """One dict per zone: shape, colour (worst meter status in the zone), its meters and the numbers shown on the map.

    status  : {meter index: "red" | "amber"} for meters that currently have an alert
    gap_row : supply-vs-meters gap for each zone at the chosen time
    """
    zones = []
    for z, poly in enumerate(zone_polygons()[:n_zones]):
        ms = range(z * per_zone, (z + 1) * per_zone)
        red = sum(status.get(m) == "red" for m in ms)
        amber = sum(status.get(m) == "amber" for m in ms)
        healthy = per_zone - red - amber
        gap = max(float(gap_row[z]), 0.0)   # a small negative gap is just noise
        level = "red" if red else "amber" if amber else "green"
        flagged = red + amber
        meters = [dict(name=meter_name(m), pos=pos, color=COLORS[status.get(m, "green")], state=STATE[status.get(m, "green")])
                  for m, pos in zip(ms, meter_points(z, per_zone))]
        zones.append(dict(
            name=f"Zone {z + 1}", path=poly, label=zone_label_point(z), meters=meters, color=COLORS[level],
            line2=(f"{flagged} flagged" if flagged else "all healthy") + f" · gap {gap:.0%}",
            popup=(f"<b>Zone {z + 1}</b><br>Healthy meters: {healthy}<br>Suspicious: {amber}<br>"
                   f"Alert: {red}<br>Supply vs meters gap: {gap:.0%}"),
        ))
    return zones


_TEMPLATE = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="origin">
__LEAFLET_CSS__
<style>
  html, body { margin: 0; height: 100%; background: #1a1a1c; font-family: system-ui, sans-serif; }
  #map { position: absolute; inset: 0; }
  .zl { position: absolute; transform: translate(-50%, -50%); pointer-events: none; white-space: nowrap;
        background: rgba(20,20,22,.85); color: #fff; font: 700 16px/1.35 system-ui, sans-serif;
        padding: 6px 10px; border-radius: 6px; border-left: 3px solid #888; }
  .zl span { display: block; font-weight: 500; font-size: 14px; color: #e4e4e4; }
  #legend { position: absolute; left: 8px; bottom: 8px; z-index: 5; pointer-events: none; color: #fff;
            background: rgba(20,20,22,.85); font: 13px system-ui, sans-serif; padding: 5px 10px; border-radius: 6px; }
  #legend i { display: inline-block; width: 11px; height: 11px; border-radius: 2px; margin: 0 4px 0 8px; }
  #legend i:first-child { margin-left: 0; }
  .err { color: #fff; padding: 16px; font-size: 13px; }
  .gm-style .gm-style-iw-c { color: #222; }
</style></head><body>
<div id="map"></div>
<div id="legend"><i style="background:#1D9E75"></i>healthy<i style="background:#EF9F27"></i>suspicious<i style="background:#E24B4A"></i>alert</div>
<script>
const ZONES = __ZONES__;
const DARK = [
  {elementType: "geometry", stylers: [{color: "#212126"}]},
  {elementType: "labels.text.fill", stylers: [{color: "#9a9aa2"}]},
  {elementType: "labels.text.stroke", stylers: [{color: "#212126"}]},
  {featureType: "road", elementType: "geometry", stylers: [{color: "#34343b"}]},
  {featureType: "water", elementType: "geometry", stylers: [{color: "#101a26"}]},
  {featureType: "poi", stylers: [{visibility: "off"}]},
];
function labelHtml(z) { return '<div class="zl" style="border-left-color:' + z.color + '">' + z.name + '<span>' + z.line2 + '</span></div>'; }
function showError(msg) { document.getElementById("map").innerHTML = '<div class="err">' + msg + '</div>'; }
__BODY__
</script>__SCRIPT_TAG__</body></html>"""

_GOOGLE_BODY = """
window.gm_authFailure = function () {
  showError("Google Maps rejected the API key. Check that the Maps JavaScript API is enabled and the key allows this site.");
};
function initMap() {
  const map = new google.maps.Map(document.getElementById("map"), {
    center: {lat: ZONES[0].label[0], lng: ZONES[0].label[1]}, zoom: 13, styles: DARK,
    disableDefaultUI: true, zoomControl: true, gestureHandling: "cooperative",
  });
  const info = new google.maps.InfoWindow();
  const bounds = new google.maps.LatLngBounds();
  class ZoneLabel extends google.maps.OverlayView {
    constructor(z) { super(); this.z = z; }
    onAdd() { this.div = document.createElement("div"); this.div.innerHTML = labelHtml(this.z);
              this.getPanes().overlayLayer.appendChild(this.div); }
    draw() { const p = this.getProjection().fromLatLngToDivPixel(new google.maps.LatLng(this.z.label[0], this.z.label[1]));
             this.div.style.position = "absolute"; this.div.style.left = p.x + "px"; this.div.style.top = p.y + "px"; }
    onRemove() { this.div.remove(); }
  }
  ZONES.forEach(function (z) {
    const path = z.path.map(function (p) { return {lat: p[0], lng: p[1]}; });
    path.forEach(function (p) { bounds.extend(p); });
    const poly = new google.maps.Polygon({paths: path, strokeColor: z.color, strokeOpacity: 0.95, strokeWeight: 2,
                                          fillColor: z.color, fillOpacity: 0.35, map: map});
    poly.addListener("click", function (e) { info.setContent(z.popup); info.setPosition(e.latLng); info.open(map); });
    new ZoneLabel(z).setMap(map);
    bounds.extend({lat: z.label[0], lng: z.label[1]});
    z.meters.forEach(function (m) {
      const flagged = m.state !== "healthy";
      const mk = new google.maps.Marker({position: {lat: m.pos[0], lng: m.pos[1]}, map: map, title: m.name + " · " + m.state,
        zIndex: flagged ? 20 : 10,
        icon: {path: google.maps.SymbolPath.CIRCLE, scale: flagged ? 8 : 6, fillColor: m.color, fillOpacity: 1,
               strokeColor: "#ffffff", strokeWeight: flagged ? 2 : 1.2}});
      mk.addListener("click", function () { info.setContent("<b>" + m.name + "</b><br>" + z.name + " · " + m.state);
                                            info.setPosition(mk.getPosition()); info.open(map); });
    });
  });
  map.fitBounds(bounds, 30);
}
"""

_LEAFLET_BODY = """
const map = L.map("map", {attributionControl: true, zoomSnap: 0});
const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/";
const ATTR = "Tiles &copy; Esri &mdash; Esri, HERE, Garmin, OpenStreetMap contributors";
L.tileLayer(ESRI + "World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", {attribution: ATTR, maxNativeZoom: 16, maxZoom: 18}).addTo(map);
L.tileLayer(ESRI + "World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}", {maxNativeZoom: 16, maxZoom: 18}).addTo(map);
const all = [];
ZONES.forEach(function (z) {
  z.path.forEach(function (p) { all.push(p); });
  L.polygon(z.path, {color: z.color, weight: 2, fillColor: z.color, fillOpacity: 0.35}).addTo(map).bindPopup(z.popup);
  L.marker(z.label, {interactive: false, icon: L.divIcon({className: "", html: labelHtml(z), iconSize: [0, 0]})}).addTo(map);
  all.push(z.label);
  z.meters.forEach(function (m) {
    const flagged = m.state !== "healthy";
    L.circleMarker(m.pos, {radius: flagged ? 8 : 6, color: "#ffffff", weight: flagged ? 2 : 1.2, fillColor: m.color, fillOpacity: 1})
      .addTo(map).bindTooltip(m.name + " · " + m.state).bindPopup("<b>" + m.name + "</b><br>" + z.name + " · " + m.state);
  });
});
map.fitBounds(all, {padding: [30, 30]});
"""


def zone_map_html(zones, api_key=None):
    """Full HTML page for st.components.v1.html. Uses Google Maps when api_key is given, else Leaflet."""
    data = json.dumps(zones)
    if api_key:
        key = api_key.strip()
        script = (f'<script async src="https://maps.googleapis.com/maps/api/js?key={key}&callback=initMap" '
                  'onerror="showError(\'Could not load Google Maps. Check the internet connection.\')"></script>')
        return (_TEMPLATE.replace("__LEAFLET_CSS__", "").replace("__ZONES__", data)
                .replace("__BODY__", _GOOGLE_BODY).replace("__SCRIPT_TAG__", script))
    css = '<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">'
    script = '<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>'
    # Leaflet must load before the inline code runs, so its script tag goes first
    page = (_TEMPLATE.replace("__LEAFLET_CSS__", css).replace("__ZONES__", data)
            .replace("__BODY__", _LEAFLET_BODY).replace("__SCRIPT_TAG__", ""))
    return page.replace("<script>\nconst ZONES", script + "\n<script>\nconst ZONES", 1)
