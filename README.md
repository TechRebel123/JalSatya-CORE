# JalSatya dashboard (prototype)

Run:
    pip install -r requirements.txt
    streamlit run app.py

Files:
- data_gen.py : synthetic data (50 meters, 5 zones, 5 days) and the six scenarios
- detect.py   : rules, supply-vs-meters cross-check, Isolation Forest score, evaluation
- geo.py      : synthetic zone shapes for the map (change CENTER to move them)
- zone_map.py : the zone map (Google Maps, or an OpenStreetMap fallback with no key)
- app.py      : the four views (Overview, Meter grid, Alerts, Results)

The first 2 days are the verified baseline. Attacks start on day 3 or 4. All data is synthetic.

Zone map (Meter grid tab, top right):
- Shows the 5 zones, coloured by the worst meter status in each zone, with each zone's 10 meters as dots inside it. Hover or click a dot or zone for details.
- To use Google Maps, give it an API key with the Maps JavaScript API enabled, in any one of these ways:
    1. Sidebar > Map settings > paste the key
    2. Environment variable:  GOOGLE_MAPS_API_KEY=your_key streamlit run app.py
    3. .streamlit/secrets.toml:  GOOGLE_MAPS_API_KEY = "your_key"
- With no key, the map falls back to OpenStreetMap so the page still works.
- Restrict the key to your site (for example localhost:8501) in the Google Cloud console.

Default view size (top of app.py):
- UI_ZOOM = 0.7 sets the size of the main page, SIDEBAR_ZOOM = 0.9 the left panel. 1 is normal size, 0.5 is like the browser at 50%.
- CHART_H sets the graph height and MAP_HEIGHT the map height.
- If the map shows an "API KEY REQUIRED" watermark, you are running an old zone_map.py. The current one uses Esri tiles, which need no key.

Alert charts (v2):
- Each alert chart has a red window from the estimated start of the problem to the moment it was detected, a dashed line at detection, and a label with what happened and where (zone and meters).
- The start time is estimated from the data (a change-point fit), not read from the answer key.
- Chart legends now sit above the plot so series names are never cut off.

Live device (v3):
- firmware/jalsatya_meter/jalsatya_meter.ino : upload to the ESP32 with the Arduino IDE (board: ESP32 Dev Module)
- live_bridge.py : python live_bridge.py --port COM5   (or --simulate to test without hardware). Needs: pip install pyserial
- attack.py      : python attack.py tamper | replay | forge   (run while the bridge is running)
- The "Live device" tab shows the real meter. The 50 meters elsewhere stay simulated.
- Change the secret in BOTH the .ino and live_bridge.py before the demo.

Wi-Fi mode (v4): the ESP32 sends over your phone hotspot.
- Laptop and ESP32 both join the hotspot. Put the laptop's hotspot IP and the hotspot name/password into the .ino.
- python live_bridge.py --http      (shows the laptop IP)    |    python test_device.py   (fake ESP32 for testing)
- Windows firewall: allow port 8000 (see the step list in the chat).

Login and billing (v5):
- The app now opens on a DEMO login. Admin: 9999900000 / admin123. Customer: 9999911111 / demo123. OTP for both: 123456 (shown on screen, no SMS).
- Customer sees their live meter, bill and alerts. Admin sees everything plus the live meter, bills and sign-in activity.
- live_data.py holds the live-meter rules: LEAK_SECONDS (default 90) is the non-stop flow time that raises a leak alert.
- billing.py holds the illustrative tariff. Bills of meters with data alerts go "On hold" with a provisional amount.
