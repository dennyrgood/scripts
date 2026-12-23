#!/usr/bin/env python
"""Generic one-panel trip map + clickable page for an existing Immich album (from trip_2026_10.py, which has the two-panel version).
usage: trip_build.py TRIP VERSION      TRIP in: germany2019 spain2019 cruise2019 cruise2018a cruise2018b australia2017 prague2017 italy2016 bekah2015 cruise2015 suriname2015 oregon2015 california2014 donovan2014 nltrain2014 suriname2014 london_brussels2012 cruise2012 london_amsterdam2012 williamsburg2012 chicago2011 cruise2011 ri2011 transcruise2024 us_cruise2024 europe2024 us_canada2023 creighton2023 may_cruise2023 uk_cruise2022 transatlantic2022 fjords2022 bilbao2022 joe_europe2022 bekah_paris2022 jeff_visit2022 back_to_us2022 prague2022 ncl_cruise2022 ncl_florida2022 bcn_cruise2023 us_visit2021 msc2026 ri2026
CFG key home=PLACE: no-GPS photos on a day with no geotagged photo go to PLACE (land trips) instead of the nearest geotag in time
CFG keys: dropfn=[filenames to drop], unfix=True blanks GPS that has no country (stale fixes) so the photo is placed by time
Read-only. Photo list from ../album_survey/cache (no refetch); GETs only thumbnails not already on disk, one at a time.
Writes ~/Downloads/trip_<slug>_interactive_<VERSION>.html (map embedded; the PNG goes to a temp folder); refuses to overwrite.
Needs geo/ne_50m_admin_0_countries.geojson (+ admin_1 states for 'states' trips), public Natural Earth, not committed."""
import os, sys, json, math, io, base64, time, bisect, datetime as dtm, collections, html as _h, requests
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "..", "album_survey", "cache")
TRIP, VER = sys.argv[1], sys.argv[2]
CFG = {
 "germany2019": dict(album="2019 05 Germany Trip w Jeff", slug="2019_05_germany", W=1500, PW=1340, bbox=(6.0, 12.4, 47.3, 51.3), mode="land",
   city={"Hallbergmoos": "Munich", "Fellbach": "Fellbach (Stuttgart)"}, drop=[],
   route=["Köln", "Oberwesel", "Fellbach (Stuttgart)", "Munich", "Hohenschwangau", "Munich"],
   lab={"Köln": (-1, 0), "Oberwesel": (-1, 0), "Fellbach (Stuttgart)": (1, 0), "Munich": (-1, -6), "Hohenschwangau": (-1, 6)},
   sub="Köln - Oberwesel - Stuttgart area - Munich - Hohenschwangau",
   notes=["Dashed orange outline = no GPS (29 photos), placed at the nearest geotagged place in time.", "14 photos have no camera model (uploaded in bulk 2026-06-23); kept at your request.", "Munich includes Hallbergmoos (May 28, probably the airport)."]),
 "spain2019": dict(album="2019 10 Spain w Bekah", slug="2019_10_spain", W=1600, PW=1500, bbox=(-7.8, 1.4, 36.8, 41.2), mode="land",
   city={}, drop=[], route=["Madrid", "Valencia", "Sevilla", "Madrid"],
   lab={"Madrid": (1, -8), "Valencia": (1, 0), "Sevilla": (-1, 0)}, sub="Madrid - Valencia - Sevilla - Madrid",
   notes=["Dashed orange outline = no GPS (37 photos), placed at the nearest geotagged place in time.", "Oct 2: 33 photos have no GPS and no camera model (uploaded in bulk 2026-06-23). They are 3 days after the last geotagged photo (Madrid, Sep 29) and are placed at Madrid, so their location is a guess. Kept at your request."]),
 "cruise2019": dict(album="2019 03 Trans cruise to Rome", slug="2019_03_trans_cruise", W=2400, PW=2300, bbox=(-83, 19, 24.5, 44.5), mode="sea",
   city={"Ponta Delgada": "Ponta Delgada (Azores)", "Catalan Bay": "Gibraltar", "Burriana": "Valencia", "Stintino": "Stintino (Sardinia)", "Vatican City": "Rome / Vatican", "Rome": "Rome / Vatican", "Fiumicino": "Rome / Vatican"},
   drop=["2019-03-28"], route=["Miami", "At sea, Apr 2", "Ponta Delgada (Azores)", "Gibraltar", "At sea, Apr 9", "Valencia", "Stintino (Sardinia)", "Rome / Vatican"],
   lab={"Miami": (1, 0), "Ponta Delgada (Azores)": (1, -22), "Gibraltar": (-1, 30), "Valencia": (-1, -4), "Stintino (Sardinia)": (1, 22), "Rome / Vatican": (1, -4)},
   sub="Miami - Atlantic - Azores - Gibraltar - Valencia - Sardinia - Rome", fl=True, tint=["Spain", "Portugal"],
   notes=["Orange dots = no GPS at sea (Apr 2 and Apr 9), placed along the route by time (approximate).", "Start: the album's Mar 28 photos in Florida (Boulevard Gardens, Twin Lakes) are dropped at your request, so the map starts at Miami.", "Apr 8: the 31 no-GPS photos are placed at Gibraltar (same-day geotagged place).", "Dashed orange outline on a thumbnail = no GPS, placed by time. Includes 3 videos."]),
 "cruise2018a": dict(album="2018 04 Trans cruise from US to Amsterdam (Copenhagen)", slug="2018_04_trans_cruise_amsterdam", W=2400, PW=2300, bbox=(-83, 8, 24.5, 53.5), mode="sea",
   city={"Dania Beach": "Fort Lauderdale", "Rosto de Cão": "Ponta Delgada (Azores)", "Ponta Delgada": "Ponta Delgada (Azores)", "Roz-sur-Couesnon": "Mont St Michel", "Le Val-Saint-Père": "Mont St Michel", "Honfleur": "Honfleur / Le Havre", "Le Havre": "Honfleur / Le Havre"},
   drop=[], dropfn=["2018-04-30 18.26.48.jpg"], unfix=True,
   route=["Fort Lauderdale", "At sea, Apr 21", "At sea, Apr 24", "Ponta Delgada (Azores)", "Cobh", "Honfleur / Le Havre", "Mont St Michel", "Zeebrugge"],
   lab={"Fort Lauderdale": (1, 0), "Ponta Delgada (Azores)": (1, 0), "Cobh": (-1, 0), "Honfleur / Le Havre": (1, 6), "Mont St Michel": (-1, 12), "Zeebrugge": (1, -8)},
   sub="Fort Lauderdale - Atlantic - Azores - Cobh - Normandy (Honfleur / Le Havre, Mont St Michel) - Zeebrugge", fl=True, tint=["Portugal", "Ireland"],
   notes=["Orange dots = no usable GPS at sea (Apr 21, 24, 26), placed along the route by time (approximate). Five Apr 20-24 photos carried the same stale fix off Fort Lauderdale (26.25 N, 79.18 W); their GPS is ignored.", "Dropped at your request: 2018-04-30 18.26.48.jpg (stray GPS in Vestal, NY).", "Includes the album '2018 05 Dennis visit to Mont St Michael' - all 120 of its photos are already in this album. May 2: the GoPro and Sony photos have no GPS and are placed at Mont St Michel (same-day geotagged place).", "Sony DSC-HX80 photos keep their stored times (checked with you).", "Dashed orange outline on a thumbnail = no GPS, placed by time."]),
 "cruise2018b": dict(album="2018 12 Trans cruise Barcelona to Florida", slug="2018_12_trans_cruise_barcelona_florida", W=2400, PW=2300, bbox=(-83, 6, 21.5, 44.5), mode="sea",
   city={"Breña Alta": "Santa Cruz de la Palma", "Jupiter Island": "Jupiter Island / Sewall's Point", "Sewall's Point": "Jupiter Island / Sewall's Point", "Las Palmas de Gran Canaria": "Las Palmas (Gran Canaria)"},
   drop=[], dropfn=["2018-12-13 20.58.52.jpg"], unfix=True,
   route=["Barcelona", "At sea, Dec 10", "Las Palmas (Gran Canaria)", "Santa Cruz de la Palma", "At sea, Dec 17", "Nassau", "Jupiter Island / Sewall's Point"],
   lab={"Barcelona": (-1, 0), "Las Palmas (Gran Canaria)": (1, 26), "Santa Cruz de la Palma": (-1, -22), "Nassau": (1, 6), "Jupiter Island / Sewall's Point": (1, -12)},
   sub="Barcelona - Las Palmas - La Palma - Atlantic - Nassau - Florida", fl=True, tint=["Spain", "Bahamas"],
   notes=["Orange dots = no GPS at sea (Dec 9-11 and 16-19), placed along the route by time (approximate; the straight line from Barcelona crosses Spain's coast, the ship actually went round it via Gibraltar).", "Dropped at your request: 2018-12-13 20.58.52.jpg (stray GPS in Apalachin, NY).", "Dec 6-8: the Sony RX100M6 and other no-GPS photos are placed at Barcelona (same-day geotagged place).", "Dashed orange outline on a thumbnail = no GPS, placed by time."]),
 "australia2017": dict(album="2017 02 Australia visit to Carl", slug="2017_02_australia", W=2000, PW=1900, bbox=(146.5, 155.0, -36.0, -30.5), mode="land",
   city={"Anna Bay": "Port Stephens", "Nelson Bay": "Port Stephens", "Shoal Bay": "Port Stephens", "Lemon Tree Passage": "Port Stephens", "Eastwood": "Sydney", "Dundas Valley": "Sydney", "Parramatta": "Sydney", "Carlingford": "Sydney", "Darlinghurst": "Sydney", "Wolli Creek": "Sydney"},
   drop=["2018-09-28"], home="Sydney", route=["Sydney", "Port Stephens", "Sydney"],
   lab={"Sydney": (1, 6), "Port Stephens": (1, -4)}, sub="Sydney (home base) - Port Stephens (Anna Bay, Shoal Bay) - Sydney",
   notes=["Dashed orange outline = no GPS, placed by time. Only 59 of the 364 photos have GPS (iPhone 6 Plus, Feb 23 - Mar 6).", "Sydney is the home base (your answer). No-GPS photos on days with no geotagged photo at all (Feb 19-22, 25, 26, Mar 1, 7, 12, 13: Sony DSC-HX80 and photos with no camera model) are placed at Sydney. Feb 25-26 (188 photos) could also have been at Port Stephens: check.", "No-GPS photos on Feb 23-24 and other days that have a geotagged photo go to that day's place.", "Dropped at your request: 2 photos dated 2018-09-28, far from the trip."]),
 "prague2017": dict(album="2017 10 Prague and Berlin w Carl", slug="2017_10_prague_berlin", W=1900, PW=1800, bbox=(5.5, 19.5, 47.2, 55.0), mode="land",
   city={"Kněževes": "Prague"}, drop=[], route=["Berlin", "Prague"],
   lab={"Berlin": (1, 0), "Prague": (1, 0)}, sub="Berlin (Oct 19-21) - Prague (Oct 22-25)",
   notes=["Dashed orange outline = no GPS (2 photos), placed at the nearest geotagged place in time (both in Prague).", "Prague includes Kněževes (2 photos on Oct 25, probably the airport)."]),
 "italy2016": dict(album="2016 11 Italy Trip w Laura", slug="2016_11_italy", W=1600, PW=1500, bbox=(5.5, 15.0, 42.5, 47.0), mode="land",
   city={"Vizzola Ticino": "Milan"}, drop=["2015-05-17", "2016-10-16"], dropfn=["2016-11-01 19.14.13.jpg"],
   route=["Milan", "Florence", "Milan"], lab={"Milan": (-1, 0), "Florence": (1, 0)},
   sub="Milan - Florence (Oct 18-19) - Milan",
   notes=["Dashed orange outline = no GPS (126 photos), placed at the nearest geotagged place in time.", "Dropped 6 photos: 2 from May 2015, 3 in New York (Oct 16) and 1 in Queens (Nov 1).", "Milan includes Vizzola Ticino (probably Malpensa airport)."]),
 "bekah2015": dict(album="2015 05 - Bekah SU Graduation Trip", slug="2015_05_bekah_graduation_trip", W=1800, PW=1700, bbox=(3.2, 13.8, 42.2, 46.4), mode="land",
   city={"Serravalle Scrivia": "Milan"}, drop=["2016-10-19"], dropfn=["IMG_0806.JPG", "IMG_0807.JPG"],
   route=["Milan", "Florence", "Venice", "Pisa", "Nice", "Avignon", "Nice", "Milan"],
   lab={"Milan": (-1, 0), "Florence": (1, 8), "Venice": (1, 0), "Pisa": (-1, 6), "Nice": (1, 4), "Avignon": (-1, 0)},
   sub="Milan - Florence - Venice - Pisa - Nice - Avignon - Nice - Milan (May 15-26, 2015)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time (most photos on May 15-21 have no GPS).", "Dropped: 1 photo from Oct 2016 (not this trip) and 2 photos from May 24, 16:28 (at your request).", "Milan includes Serravalle Scrivia (1 photo on May 25, on the way back from Nice)."]),
 "cruise2015": dict(album="2015 10 27 Transatlantic Cruise", slug="2015_10_trans_cruise_southampton_new_york", W=2400, PW=2300, bbox=(-82, 6, 35.5, 55.5), mode="sea",
   city={"Bayonne": "New York / Bayonne", "New York City": "New York / Bayonne"}, drop=["2015-10-28", "2015-10-30"],
   dropfn=["2015-10-27 12.29.41.png", "2015-10-31 19.15.19.png", "2015-11-05 12.04.10.jpg"],
   route=["Southampton", "At sea, Oct 31", "At sea, Nov 3", "New York / Bayonne"],
   lab={"Southampton": (1, 0), "New York / Bayonne": (-1, 0), "Floris": (1, 0)},
   sub="Southampton - Atlantic - New York / Bayonne (Oct 27 - Nov 4, 2015)", fl=True, tint=["United Kingdom"],
   notes=["Orange dots = no GPS at sea, placed along the route by time (approximate).", "Dropped at your request: 2015-10-27 12:29, all of Oct 28, Oct 30, 2015-10-31 20:15 and 2015-11-05 13:04.", "Dashed orange outline = no GPS, placed by time."]),
 "suriname2015": dict(inset=dict(bbox=(-55.32, -55.07, 5.74, 5.86), w=650, side="right", lab={"Meerzorg": (1, 0), "Paramaribo": (-1, -8), "Lelydorp": (1, 0)}), album="2015 12 Trip to Suriname", slug="2015_12_suriname", W=1600, PW=1500, bbox=(-58.6, -52.4, 1.6, 6.6), mode="land",
   city={"Meerzorg": "Paramaribo"}, drop=[], tint=["Suriname"],
   route=["Paramaribo", "Lelydorp", "Paramaribo"], lab={"Paramaribo": (1, -6), "Lelydorp": (-1, 8)},
   sub="Paramaribo - Lelydorp (Dec 24, 2015 - Jan 3, 2016)",
   notes=["Dashed orange outline = no GPS (13 photos), placed at the nearest geotagged place in time.", "Paramaribo includes Meerzorg (across the river, 2 photos on Dec 25)."]),
 "oregon2015": dict(album="2015 03 - Oregon with Carl", slug="2015_03_oregon", W=1600, PW=1500, bbox=(-125.0, -118.0, 43.5, 47.5), mode="land",
   city={}, drop=[], fl=True, tint_states=["Washington"], route=["Portland", "North Bonneville"], lab={"Portland": (-1, 0), "North Bonneville": (1, 0)},
   sub="Portland - North Bonneville, Washington (Mar 28-29, 2015)",
   notes=["Dashed orange outline = no GPS (174 photos), placed at the nearest geotagged place in time. 147 of the 184 photos on Mar 28 and all 27 on Mar 29 have no GPS, so their place is approximate."]),
 "california2014": dict(album="2014 01 - Deborah Birthday Trip to California", slug="2014_01_california", W=1500, PW=1400, bbox=(-123.6, -116.4, 32.9, 38.6), mode="land",
   city={"Garden Grove": "Anaheim", "Fullerton": "Anaheim", "Burbank": "Los Angeles", "El Segundo": "Los Angeles", "Santa Monica": "Los Angeles", "Marina": "Pacific Grove", "El Cerrito": "San Francisco"},
   drop=[], dropfn=["IMG_2707.JPG", "2014-01-09 13.34.23.jpg", "2014-01-09 20.45.01.jpg", "2014-01-12 10.14.27.jpg"],
   fl=True, tint_states=["California"], route=["Los Angeles", "Anaheim", "Los Angeles", "Cambria", "Pacific Grove", "San Francisco", "Pacific Grove"],
   lab={"Los Angeles": (-1, -10), "Anaheim": (1, 8), "Cambria": (-1, 0), "Pacific Grove": (-1, 0), "San Francisco": (-1, -4)},
   sub="Los Angeles area - Anaheim - Cambria - Pacific Grove - San Francisco (Jan 7-13, 2014)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "Dropped at your request: 4 no-GPS photos (Jan 8 09:31, both Jan 9, Jan 12 11:14).", "Anaheim includes Garden Grove and Fullerton; Los Angeles includes Burbank, El Segundo and Santa Monica; Pacific Grove includes Marina; San Francisco includes El Cerrito.", "Photos dated Jan 15-23 and 2018-09-28 are still included and are placed by time (not removed)."]),
 "donovan2014": dict(album="2014 04 Month of Donovan - NC Cleveland Ship Hershey DC", slug="2014_04_month_of_donovan", W=1700, PW=1600, bbox=(-88.5, -73.0, 24.4, 42.8), mode="land",
   city={"University Park": "Miami", "Fountainebleau": "Miami", "Mount Vernon Triangle": "Washington DC", "Funkstown": "Shippensburg / Hershey", "Shippensburg": "Shippensburg / Hershey", "Hershey": "Shippensburg / Hershey", "Brook Park": "Cleveland"},
   drop=[], dropfn=["Michelle Foreman.jpg", "DSC_0724.JPG", "DSC_0162.JPG"], dropt=["2014-04-20T17:41:14"],
   fl=True, tint_states=["Florida", "North Carolina", "Pennsylvania", "Ohio", "Maryland", "District of Columbia"],
   route=["Miami", "Rowland", "Washington DC", "Shippensburg / Hershey", "Huntersville", "Shippensburg / Hershey", "Cleveland", "Miami"],
   lab={"Miami": (-1, 0), "Rowland": (1, 6), "Huntersville": (-1, 0), "Washington DC": (1, 6), "Shippensburg / Hershey": (-1, -8), "Cleveland": (-1, 0)},
   sub="Miami (ship) - Rowland NC - Washington DC - Shippensburg / Hershey - Huntersville NC - Cleveland (Mar 29 - Apr 29, 2014)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time (most photos on Mar 31, Apr 4-5, 13-14 have no GPS).", "Dropped at your request: 2014-04-04 17:17, 2014-04-20 17:41, 2014-04-21 00:04 and 2014-12-21 19:17.", "Miami includes University Park and Fountainebleau (ship); Shippensburg / Hershey includes Funkstown MD; Cleveland includes Brook Park."]),
 "nltrain2014": dict(album="2014 05 - Netherlands Train Trip - Leiden Delft Gouda - Laura and Dennis", slug="2014_05_netherlands_train_trip", W=1500, PW=1400, bbox=(3.6, 5.6, 51.7, 52.5), mode="land",
   city={}, drop=[], tint=["Netherlands"], route=["Leiden", "Delft", "Gouda"], lab={"Leiden": (-1, 0), "Delft": (-1, 0), "Gouda": (1, 0)},
   sub="Leiden - Delft - Gouda (May 26, 2014, one day)",
   notes=["Dashed orange outline = no GPS (82 photos), placed at the nearest geotagged place in time (all on the same day)."]),
 "suriname2014": dict(inset=dict(bbox=(-55.20, -55.12, 5.80, 5.86), w=650, side="right", lab={"Meerzorg": (1, 6), "Paramaribo": (1, -6)}), album="2014 12 - Dennis' trip to Suriname", slug="2014_12_suriname", W=1600, PW=1500, bbox=(-58.6, -52.4, 1.6, 6.6), mode="land",
   city={"Meerzorg": "Paramaribo"}, drop=[], tint=["Suriname"], route=[], lab={"Paramaribo": (1, 0)},
   sub="Paramaribo (Dec 26, 2014 - Jan 7, 2015)",
   notes=["Dashed orange outline = no GPS (276 photos), placed at the nearest geotagged place in time.", "Paramaribo includes Meerzorg (across the river). Every geotagged photo is in the Paramaribo area."]),
 "london_brussels2012": dict(album="2012 01 London, Brussels and Amsterdam - Bekah and Dad", albums=["2012 01 - Brussels Amsterdam Maastricht - Bekah and Dad", "2012 01 London Bekah and Dad"], window=("2012-01-24", "2012-02-06"),
   slug="2012_01_london_brussels_amsterdam", W=1700, PW=1600, bbox=(-2.0, 6.8, 49.9, 53.1), mode="land",
   city={"Kensington": "London", "City of London": "London", "City of Westminster": "London", "King's Cross": "London", "Clerkenwell": "London", "Holborn": "London", "Baambrugge": "Amsterdam", "Abcoude": "Amsterdam", "Maarssen": "Amsterdam", "Duivendrecht": "Amsterdam", "Lijnden": "Amsterdam"},
   drop=[], dropfn=["2012-01-24 20.16.47.jpg", "EmilyTeeth_2012_01_24.jpg"], dropcity=["Floris", "Shippensburg"],
   route=["London", "Brussels", "Maastricht", "Amsterdam"], lab={"London": (-1, 0), "Brussels": (-1, 6), "Maastricht": (1, 6), "Amsterdam": (1, -4)},
   sub="London (Jan 25-26) - Brussels (Jan 27) - Maastricht (Jan 28) - Amsterdam (Jan 29 - Feb 5, 2012)",
   notes=["Combines the albums '2012 01 London Bekah and Dad' and '2012 01 - Brussels Amsterdam Maastricht - Bekah and Dad', plus 161 Amsterdam photos (Jan 30 - Feb 5) that are in no album.", "Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "Dropped: 2 photos on Jan 25 at 02:16 / 02:22 (your request), 1 stray in Floris VA (Jan 24) and 1 in Shippensburg (Feb 6).", "London includes Kensington, City of London, Westminster, King's Cross, Clerkenwell, Holborn; Amsterdam includes Baambrugge, Abcoude, Maarssen, Duivendrecht, Lijnden."]),
 "cruise2012": dict(album="2012 03 Cruise w Laura", window=("2012-03-10", "2012-03-18"), slug="2012_03_cruise_baltimore", W=1500, PW=1400, bbox=(-85.0, -71.0, 23.0, 41.0), mode="sea",
   city={"South Baltimore": "Baltimore", "Fells Point": "Baltimore", "Cape Saint Claire": "Baltimore", "Stevensville": "Baltimore", "Annapolis": "Baltimore", "Green Haven": "Baltimore", "Hughesville": "Baltimore", "Cape Charles": "Chesapeake Bay (Cape Charles)", "Gwynn": "Chesapeake Bay (Cape Charles)", "Tangelo Park": "Orlando (Tangelo Park)"},
   drop=[], dropcity=["Shippensburg"], fl=True, tint_states=["Maryland", "Virginia", "Florida"], tint=["Bahamas"],
   route=["Baltimore", "Chesapeake Bay (Cape Charles)", "Cape Canaveral", "Nassau", "Key West", "Chesapeake Bay (Cape Charles)", "Baltimore"],
   lab={"Baltimore": (-1, 0), "Chesapeake Bay (Cape Charles)": (1, 0), "Orlando (Tangelo Park)": (-1, -4), "Cape Canaveral": (1, 8), "Nassau": (1, -4), "Key West": (-1, 10)},
   sub="Baltimore - Chesapeake Bay - Cape Canaveral - Nassau - Key West - back (Mar 10-18, 2012)",
   notes=["Includes 1 Key West photo (Mar 16) that is in no album.", "Dashed orange outline = no GPS, placed by time.", "Dropped: 1 stray photo in Shippensburg (Mar 12).", "Baltimore includes Annapolis, Stevensville, Cape Saint Claire, Fells Point, Green Haven and Hughesville (Mar 10-12). Orlando (Tangelo Park, 2 photos on Mar 13) is shown as its own dot and is not on the route."]),
 "london_amsterdam2012": dict(album="2012 05 London and Amsterdam - Sarah, Bekah, and Dad", albums=["2012 05 - Amsterdam - Sarah, Bekah, and Dad", "2012 05 London w Sarah"], window=("2012-05-24", "2012-06-05"),
   slug="2012_05_london_amsterdam", W=1700, PW=1600, bbox=(-2.4, 7.2, 50.4, 53.6), mode="land",
   city={"Kensington": "London", "City of London": "London", "King's Cross": "London"}, drop=[], dropcity=["Pacific Grove", "Gilroy", "Shippensburg"],
   route=["London", "Amsterdam"], lab={"London": (-1, 0), "Amsterdam": (1, 0)}, sub="London (May 24-26) - Amsterdam (May 27-31, 2012)",
   notes=["Combines '2012 05 London w Sarah' and '2012 05 - Amsterdam - Sarah, Bekah, and Dad', plus a few photos in no album (May 26, 31, Jun 5).", "Dashed orange outline = no GPS, placed at the nearest geotagged place in time (212 on May 25, 190 on May 28 have no GPS).", "Dropped: 4 stray photos with GPS in California (Pacific Grove, Gilroy) and Shippensburg."]),
 "williamsburg2012": dict(album="2012 10 Williamsburg Virgina Beach Family Trip", window=("2012-10-13", "2012-10-15"), slug="2012_10_williamsburg_virginia_beach", W=1500, PW=1400, bbox=(-78.4, -75.2, 36.3, 38.8), mode="land",
   city={}, drop=[], fl=True, tint_states=["Virginia"], route=["Norfolk", "Virginia Beach", "Williamsburg", "Fredericksburg"],
   lab={"Norfolk": (-1, 4), "Williamsburg": (-1, 0), "Virginia Beach": (1, 0), "Fredericksburg": (-1, 0)},
   sub="Norfolk - Virginia Beach - Williamsburg - Fredericksburg (Oct 13-15, 2012)",
   notes=["Includes 1 photo (Oct 14) that is in no album.", "Dashed orange outline = no GPS (217 photos), placed at the nearest geotagged place in time. 192 photos on Oct 13 have no GPS and only 1 geotagged photo (Norfolk) that day, so their place is a guess."]),
 "chicago2011": dict(album="2011 11 Chicago Museum", window=("2011-11-05", "2011-11-07"), slug="2011_11_chicago_museum", W=1500, PW=1400, bbox=(-94.0, -82.0, 37.5, 47.0), mode="land",
   inset=dict(bbox=(-88.8, -86.8, 41.2, 42.6), w=430, pos="br", lab={"Chicago": (1, 0)}), city={}, drop=[], dropfn=["2011 11 Chicago.MOV", "2011 11 Chicago (2).MOV", "2011 11 Chicago (130).JPG"], dropcity=["Shippensburg", "Oak Grove"],
   fl=True, tint_states=["Illinois"], route=[], lab={"Chicago": (1, 0)}, sub="Chicago (Nov 5, 2011)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "Dropped: your 3 photos (Nov 5 09:24 and 09:26, Nov 7 11:17) plus 2 strays with GPS outside Chicago (Shippensburg PA on Nov 6, Oak Grove VA on Nov 7).", "Includes 3 photos that are in no album."]),
 "cruise2011": dict(album="2011 11 Cruise w Laura", window=("2011-11-20", "2011-12-02"), slug="2011_11_cruise_puerto_rico", W=1500, PW=1400, bbox=(-80.5, -60.0, 15.0, 43.0), mode="sea",
   city={"Union Beach": "New York area (Bayonne / Union Beach)", "Bayonne": "New York area (Bayonne / Union Beach)"}, drop=[],
   fl=True, tint_states=["New Jersey"], tint=["Puerto Rico"],
   route=["New York area (Bayonne / Union Beach)", "At sea, Nov 23", "San Juan", "Fajardo", "New York area (Bayonne / Union Beach)"],
   lab={"New York area (Bayonne / Union Beach)": (-1, 0), "San Juan": (-1, -6), "Fajardo": (1, 8)},
   sub="New York / Bayonne - Atlantic - San Juan - Fajardo, Puerto Rico - back (Nov 20 - Dec 2, 2011)",
   notes=["Orange dots = no GPS at sea, placed along the route by time (approximate).", "Dashed orange outline = no GPS, placed by time.", "Bayonne has 37 GPS photos dated Nov 26, between San Juan (Nov 24) and Fajardo (Nov 27-30), which cannot be the same day-by-day route. Kept as stored, as you said the review page looked ok.", "Union Beach and Bayonne (New Jersey) are shown as one dot."]),
 "ri2011": dict(inset=dict(bbox=(-71.75, -71.25, 41.65, 42.05), w=700, side="right", lab={"Cranston": (1, 8), "West Warwick": (-1, 8), "Providence": (1, -8), "North Smithfield": (1, 0)}),
   album="2011 06 Road trip to RI w Martha", window=("2011-06-21", "2011-06-25"), slug="2011_06_road_trip_rhode_island", W=1500, PW=1400, bbox=(-74.4, -70.4, 40.5, 42.4), mode="land",
   city={"Riverside": "Riverside (Greenwich, CT)", "West Warwick": "Cranston"}, drop=["2011-06-25"], fl=True, tint_states=["Rhode Island", "Connecticut"],
   route=["Riverside (Greenwich, CT)", "Cranston", "Providence", "North Smithfield"], lab={"Riverside (Greenwich, CT)": (-1, 0), "Cranston": (1, 12), "Providence": (1, -6), "North Smithfield": (1, -4)},
   sub="Riverside CT (Jun 21) - Cranston RI (Jun 21-22) - Providence (Jun 23) - North Smithfield (Jun 23, 2011)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "Dropped: Jun 25 (3 photos in San Francisco and 1 with no GPS). Jun 23 (Providence, North Smithfield) is back in.", "Includes photos that are in no album (Jun 21-22). Cranston includes West Warwick on the main map; the inset shows them separately (click an inset dot for its geotagged photos)."]),
 "transcruise2024": dict(album="2024 04 Transatlantic Cruise", window=("2024-04-22", "2024-05-06"), slug="2024_04_transatlantic_cruise", W=2400, PW=2300, bbox=(-83.0, 8.0, 24.5, 54.5), mode="sea",
   city={"Boulevard Gardens": "Fort Lauderdale", "Dania Beach": "Fort Lauderdale", "Somerset": "Bermuda (Somerset)", "Ponta Delgada": "Ponta Delgada (Azores)"},
   drop=[], dropt=["2024-04-27T20:21:08", "2024-04-27T20:21:31", "2024-04-27T20:21:50"], dropfn=["IMG_1167.PNG", "IMG_1170.PNG"],
   dropid=['ad9de12a-a311-46e7-9927-d7e78fae58d7', '2fef01ac-77d5-4de2-8246-d750cc38084d', '8fac7876-7d55-4ac3-a908-8aa89c4c81f1', '3c3966c5-326a-4868-9a1a-4d744dd0b1be', '3dfcbc9c-3118-4a37-98c9-3fde299623ea', '3df4bd90-e98b-4180-9b52-319603a14a18', 'fed9147b-3b5b-487b-bfce-91ba3770e08b', 'c98b2304-ee85-4413-a57f-cd58e2ad8831'],
   fl=True, tint_states=["Florida"], tint=["Portugal", "Ireland", "Bermuda"],
   route=["Fort Lauderdale", "Daytona Beach", "At sea, Apr 23", "Bermuda (Somerset)", "At sea, Apr 28", "Ponta Delgada (Azores)", "At sea, May 1", "Cobh", "Amsterdam"],
   lab={"Fort Lauderdale": (1, 10), "Daytona Beach": (1, -4), "Bermuda (Somerset)": (-1, 0), "Ponta Delgada (Azores)": (1, 0), "Cobh": (-1, 0), "Amsterdam": (1, 0)},
   sub="Fort Lauderdale - Bermuda - Azores - Cobh - Amsterdam (Apr 22 - May 5, 2024)",
   notes=["Orange dots = no GPS at sea, placed along the route by time (approximate).", "Dropped at your request: 3 photos on Apr 27 at 20:21, and 2 screenshots on Apr 30 (10:50 and 16:36; I read your '4/20' as 4/30, the times match).", "Amsterdam: only 1 of the 9 photos (May 5, 08:56:37) is kept, at your request. Daytona Beach (2 photos on Apr 22, 20:00) is kept as stored.", "Fort Lauderdale includes Dania Beach and Boulevard Gardens."]),
 "us_cruise2024": dict(inset=dict(bbox=(-71.8, -70.8, 41.4, 42.3), w=850, side="right", lab={"Cranston": (1, 8), "Warwick": (-1, 8), "Newport": (1, 0), "Woonsocket": (1, 0), "Randolph": (-1, 0)}),
   album="2024 04 US RI NYC SHIP FL CRUISE w Laura", window=("2024-04-09", "2024-04-21"), slug="2024_04_us_ri_nyc_florida_cruise", W=1500, PW=1500, bbox=(-86.0, -60.0, 24.5, 43.0), mode="land",
   city={"Fort Lee": "New York area (Fort Lee / Weehawken)", "Weehawken": "New York area (Fort Lee / Weehawken)", "Warwick": "Cranston", "Randolph": "Randolph (MA)",
         "Lampeter": "Shippensburg area (PA)", "Chambersburg": "Shippensburg area (PA)", "Shippensburg": "Shippensburg area (PA)",
         "Virginia Gardens": "South Florida", "Brownsville": "South Florida", "Golden Glades": "South Florida", "Cooper City": "South Florida", "Pembroke Pines": "South Florida", "Sunrise": "South Florida", "Hollywood": "South Florida"},
   drop=[], dropfn=["IMG_1108.JPG", "IMG_1113.PNG", "IMG_1128.PNG"], fl=True, tint_states=["Rhode Island", "Massachusetts", "New Jersey", "Pennsylvania", "Florida", "Virginia", "Maryland"],
   route=["New York area (Fort Lee / Weehawken)", "Cranston", "Newport", "Randolph (MA)", "Woonsocket", "Philadelphia", "New York area (Fort Lee / Weehawken)", "Shippensburg area (PA)", "South Florida"],
   lab={"New York area (Fort Lee / Weehawken)": (1, 6), "Cranston": (1, 8), "Newport": None, "Randolph (MA)": None, "Woonsocket": None, "Philadelphia": (-1, 4), "Shippensburg area (PA)": (-1, 0), "South Florida": (-1, 0)},
   sub="NYC - Rhode Island - Philadelphia - Pennsylvania - south Florida / ship (Apr 9-21, 2024)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "Dropped at your request: 3 screenshots/photos with no camera model (Apr 17 10:42, Apr 18 00:24 and 22:42). Includes photos in no album.", "The Rhode Island places are close together: the inset shows them separately (click an inset dot for its geotagged photos). Cranston includes Warwick.", "South Florida = Miami to Hollywood; Shippensburg area includes Chambersburg and Lampeter (Lancaster County)."]),
 "europe2024": dict(album="2024 05 Relila 16 Europe Trip", window=("2024-05-10", "2024-05-20"), slug="2024_05_relila_16_europe_trip", W=1500, PW=1400, bbox=(-1.2, 7.0, 47.6, 53.2), mode="land",
   city={"Aalsmeerderbrug": "Amsterdam", "Levallois-Perret": "Paris", "Neuilly-sur-Seine": "Paris", "Quinze-Vingts": "Paris"}, drop=[], tint=["France", "Netherlands"],
   route=["Lisse", "Rotterdam", "Gouda", "Amsterdam", "Paris", "Versailles", "Giverny", "Paris"],
   lab={"Lisse": (-1, -6), "Rotterdam": (-1, 4), "Gouda": (1, 6), "Amsterdam": (1, -6), "Paris": (1, -12), "Versailles": (-1, 16), "Giverny": (-1, -8)},
   sub="Netherlands (Lisse, Rotterdam, Gouda, Amsterdam, May 10-14) - Paris, Versailles, Giverny (May 15-19, 2024)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time (71 photos on May 17-18 have no GPS).", "All photos on the review page are included, as you said. Includes photos in no album (May 10-19).", "Amsterdam includes Aalsmeerderbrug; Paris includes Neuilly-sur-Seine, Levallois-Perret and Quinze-Vingts."]),
 "us_canada2023": dict(inset=dict(bbox=(-79.75, -78.95, 42.95, 44.0), w=750, side="right", lab={"Niagara Falls": (1, 0), "St. Catharines": (1, 4), "Toronto": (-1, 0), "Markham": (1, 0)}),
   album="2023 10 Dennis Trip to US (with Dad and Steph's trip to Canada)", albums=["2023 10 Dennis Trip to US", "2023 10 Dad and Steph's trip to Canada"], slug="2023_10_us_canada_trip", W=1500, PW=1500, bbox=(-81.5, -73.5, 39.2, 44.6), mode="land",
   city={"Shippensburg": "Shippensburg area (PA)", "Halfway": "Shippensburg area (PA)", "Manchester": "Shippensburg area (PA)", "Windsor": "Shippensburg area (PA)", "Shiremanstown": "Shippensburg area (PA)", "Hagerstown": "Shippensburg area (PA)", "Chambersburg": "Shippensburg area (PA)"}, drop=[],
   fl=True, tint_states=["Pennsylvania", "New York", "Maryland"], tint=["Canada"],
   route=["Philadelphia", "Soudersburg", "Shippensburg area (PA)", "Niagara Falls", "St. Catharines", "Toronto", "Markham", "Shippensburg area (PA)", "Philadelphia"],
   lab={"Philadelphia": (1, 4), "Soudersburg": (1, 4), "Shippensburg area (PA)": (-1, 0), "Niagara Falls": (1, 6), "St. Catharines": (-1, 14), "Toronto": (-1, -4), "Markham": (1, -10)},
   sub="Philadelphia - Pennsylvania - Niagara Falls - Toronto - Markham - back (Sep 28 - Oct 11, 2023)",
   notes=["Combines '2023 10 Dennis Trip to US' and '2023 10 Dad and Steph's trip to Canada'.", "Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "Niagara Falls is one place (Canadian and US sides, 57 photos); the zoom panel shows the Niagara / Toronto places separately.", "Shippensburg area includes Halfway, Manchester, Windsor, Shiremanstown, Chambersburg and Hagerstown (MD)."]),
 "creighton2023": dict(album="2023 08 Creighton's Visit to Europe - Amsterdam and Berlin", slug="2023_08_creighton_visit_europe", W=1900, PW=1800, bbox=(3.2, 14.8, 50.9, 53.7), mode="land",
   city={}, drop=[], tint=["Netherlands", "Germany"], route=["Gouda", "Amsterdam", "Berlin"], lab={"Gouda": (-1, 8), "Amsterdam": (-1, -6), "Berlin": (1, 0)},
   sub="Gouda (Aug 31) - Amsterdam (Sep 3-5) - Berlin (Sep 6-10, 2023)",
   notes=["Dashed orange outline = no GPS (1 photo), placed at the nearest geotagged place in time."]),
 "may_cruise2023": dict(inset=dict(bbox=(-23.2, -21.4, 63.7, 64.35), w=850, side="right", lab={"Grindavík": (1, 0), "Vogar": (-1, 0), "Sandgerði": (1, -6), "Seltjarnarnes": (-1, -10), "Hafnarfjörður": (-1, 10), "Reykjavík": (1, 10)}),
   album="2023 05 Iceland and Scotland Cruise", albums=["2023 05 On Ship", "2023 05 Akureyri Iceland", "2023 05 Reykjavik Iceland", "2023 05 Cats while we were away", "2023 05 Lerwick Shetland UK", "2023 05 Edinburgh UK"], force_album={"2023 05 Cats while we were away": "Amsterdam"}, force_day={"2023-05-23": "At sea, May 23"}, cal_places={"At sea, May 23": (-0.7, 55.6, "sea")}, datelabel={"Amsterdam": "May 12 (departure) & May 24 (return)"},
   slug="2023_05_iceland_scotland_cruise", W=1500, PW=1500, bbox=(-27.0, 9.0, 50.5, 67.2), mode="sea", unfix=True,
   city={"Queensferry": "Edinburgh", "Dalvík": "Akureyri", "Hafnarfjörður": "Reykjavik area", "Vogar": "Reykjavik area", "Grindavík": "Reykjavik area", "Reykjavík": "Reykjavik area", "Seltjarnarnes": "Reykjavik area", "Sandgerði": "Reykjavik area"}, drop=[],
   tint=["Iceland", "United Kingdom", "Netherlands"],
   route=["Amsterdam", "At sea, May 13", "At sea, May 14", "Akureyri", "Reykjavik area", "At sea, May 19", "Lerwick", "Invergordon", "Edinburgh", "At sea, May 23", "Amsterdam"],
   lab={"Amsterdam": (1, 0), "Akureyri": (1, 0), "Reykjavik area": (-1, 0), "Lerwick": (1, -4), "Invergordon": (-1, -6), "Edinburgh": (1, 4)},
   sub="Amsterdam - Akureyri - Reykjavik - Lerwick (Shetland) - Invergordon - Edinburgh - Amsterdam (May 12-24, 2023)",
   notes=["Combines the albums On Ship, Akureyri Iceland, Reykjavik Iceland, Lerwick Shetland UK and Cats while we were away. Edinburgh (May 22) is included, as the calendar shows it on that day.", "Orange dots = no GPS at sea, placed along the route by time (approximate). Dashed orange outline = no GPS, placed by time.", "The cat photos with no GPS (May 18-25) were all taken at home in Amsterdam (your note) and are placed there.", "Calendar (Iceland & Scotland Cruise, May 12 - May 24): May 23 was a day at sea and the ship arrived in Amsterdam on May 24, so the 3 no-GPS photos on May 23 are placed at sea (orange dot) and Amsterdam shows the May 24 return.", "Reykjavik area includes Grindavik, Vogar, Sandgerdi, Seltjarnarnes, Hafnarfjordur; Akureyri includes Dalvik. The zoom panel shows them separately."]),
 "uk_cruise2022": dict(album="2022 08 Cruise around UK w Laura", slug="2022_08_cruise_around_uk", W=1800, PW=1700, bbox=(-11.0, 7.0, 50.0, 58.6), mode="sea",
   city={"Kadoelen": "Amsterdam", "Zaandam": "Amsterdam", "Queensferry": "Edinburgh", "Inverness": "Inverness / Loch Ness", "Drumnadrochit": "Inverness / Loch Ness", "Milton": "Inverness / Loch Ness", "Muir of Ord": "Inverness / Loch Ness",
         "Greenock": "Glasgow / Greenock", "Glasgow": "Glasgow / Greenock", "Dunoon": "Glasgow / Greenock", "Crosshaven": "Cork", "Great Sankey": "Liverpool"}, drop=[], tint=["United Kingdom", "Ireland", "Netherlands"],
   route=["Amsterdam", "Edinburgh", "Inverness / Loch Ness", "Glasgow / Greenock", "Belfast", "Cork", "Liverpool", "Manchester", "Dover", "Amsterdam"],
   lab={"Amsterdam": (1, 0), "Edinburgh": (1, -6), "Inverness / Loch Ness": (-1, -4), "Glasgow / Greenock": (-1, 6), "Belfast": (-1, 0), "Cork": (-1, 0), "Liverpool": (-1, 4), "Manchester": (1, -2), "Dover": (1, 6)},
   sub="Amsterdam - Edinburgh - Inverness - Glasgow - Belfast - Cork - Liverpool - Dover - Amsterdam (Aug 19-30, 2022)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "Inverness / Loch Ness includes Drumnadrochit, Milton and Muir of Ord; Glasgow / Greenock includes Dunoon; Edinburgh includes Queensferry; Liverpool includes Great Sankey (Manchester shown separately).", "Amsterdam includes Kadoelen and Zaandam."]),
 "transatlantic2022": dict(album="2022 04 Transatlantic Cruise w Laura", slug="2022_04_transatlantic_cruise", W=2400, PW=2300, bbox=(-84.0, 10.0, 23.0, 54.0), mode="sea",
   city={"Saint George": "Bermuda (Saint George)", "Santa Luzia": "Funchal (Santa Luzia)", "Brugge": "Brugge (Zeebrugge)"}, drop=[],
   cal_places={"Amsterdam": (4.89, 52.37, "port")}, datelabel={"Amsterdam": "May 13 (arrival, calendar)"},
   fl=True, tint_states=["Florida"], tint=["Bermuda", "Portugal", "Spain", "Belgium"],
   route=["Miami", "At sea, Apr 30", "Bermuda (Saint George)", "At sea (GPS fix)", "At sea, May 6", "Funchal (Santa Luzia)", "Vigo", "Brugge (Zeebrugge)", "Amsterdam"],
   lab={"Miami": (1, 0), "Bermuda (Saint George)": (-1, -8), "At sea (GPS fix)": (-1, -8), "Funchal (Santa Luzia)": (1, 6), "Vigo": (-1, 0), "Brugge (Zeebrugge)": (-1, 0), "Amsterdam": (-1, -12)},
   sub="Miami - Bermuda - Atlantic - Funchal (Madeira) - Vigo - Brugge / Zeebrugge - Amsterdam (Apr 29 - May 13, 2022)",
   notes=["Orange dots = no GPS at sea, placed along the route by time (approximate). 'At sea (GPS fix)' = 2 photos on May 4 with a real GPS fix at sea (no place name).", "Dashed orange outline = no GPS, placed by time.", "Funchal = the Santa Luzia GPS place (Madeira); Brugge GPS is the Zeebrugge cruise port.", "Amsterdam (grey dot) comes from your calendar ('Cruise back to Amsterdam from Miami', Apr 29 - May 13), not from photos."]),
 "fjords2022": dict(album="2022 06 Cruise w Laura - Fyords", slug="2022_06_cruise_fjords", W=1300, PW=1200, bbox=(1.5, 14.0, 51.5, 63.5), mode="sea",
   city={}, drop=[], tint=["Norway", "Netherlands"], route=["Amsterdam", "Tysse", "Eidfjord", "Molde", "Stranda", "Amsterdam"], arc={("Stranda", "Amsterdam"): 0.14},
   datelabel={"Amsterdam": "Jun 5 (departure) & Jun 12 (return)"},
   lab={"Amsterdam": (1, 0), "Tysse": (-1, 0), "Eidfjord": (1, 0), "Molde": (1, 0), "Stranda": (1, 0)},
   sub="Amsterdam - Tysse - Eidfjord - Molde - Stranda - back to Amsterdam (Jun 5-12, 2022)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "The cruise ran Jun 5 to Jun 12 (your calendar: all-day event Jun 5 - Jun 13, so the last day is Jun 12). The photos stop on Jun 9, so the return leg to Amsterdam is drawn from the calendar, not from photos."]),
 "bilbao2022": dict(inset=dict(bbox=(-3.1, -2.3, 42.78, 43.62), w=900, side="right", lab={"Bilbao": (-1, 0), "Bakio": (-1, -4), "Bermeo": (1, -14), "Gernika-Lumo": (-1, 10), "Elantxobe": (1, 0), "Ea": (1, 16), "Lekeitio": (1, 32), "Gasteiz / Vitoria": (1, 0)}),
   album="2022 10 Bilbao Spain", slug="2022_10_bilbao_spain", W=1600, PW=1500, bbox=(-6.0, 8.0, 41.5, 53.5), mode="land",
   city={"Oosteinde": "Amsterdam", "Bilbao": "Bilbao / Basque Country", "Bakio": "Bilbao / Basque Country", "Bermeo": "Bilbao / Basque Country", "Gernika-Lumo": "Bilbao / Basque Country", "Elantxobe": "Bilbao / Basque Country", "Ea": "Bilbao / Basque Country", "Lekeitio": "Bilbao / Basque Country", "Gasteiz / Vitoria": "Bilbao / Basque Country"}, drop=[],
   tint=["Spain", "Netherlands"], route=["Amsterdam", "Bilbao / Basque Country"], lab={"Amsterdam": (1, 0), "Bilbao / Basque Country": (1, 6)},
   sub="Amsterdam - Bilbao and the Basque Country (Oct 8-16, 2022)",
   notes=["The Basque places are merged on the main map; the zoom panel shows them separately (click a dot there for its geotagged photos).", "Amsterdam includes Oosteinde (2 photos on Oct 8, the departure)."]),
 "joe_europe2022": dict(album="2022 10 Joe 16 Trip to Europe", slug="2022_10_joe_16_trip_to_europe", W=1600, PW=1500, bbox=(-2.6, 7.2, 47.6, 53.2), mode="land",
   city={"City of London": "London", "Holborn": "London", "Kensington": "London", "King's Cross": "London", "Vanves": "Paris", "Neuilly-sur-Seine": "Paris", "Quinze-Vingts": "Paris"}, drop=[], tint=["United Kingdom", "Netherlands", "France"],
   route=["London", "Amsterdam", "Paris"], lab={"London": (-1, 0), "Amsterdam": (1, 0), "Paris": (-1, 0)},
   sub="London (Sep 29 - Oct 2) - Amsterdam (Oct 2-4) - Paris (Oct 4-6, 2022)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "London includes City of London, Holborn, Kensington, King's Cross; Paris includes Vanves, Neuilly-sur-Seine, Quinze-Vingts."]),
 "bekah_paris2022": dict(inset=dict(bbox=(2.04, 2.52, 48.79, 48.91), w=1000, side="right", lab={"Paris": (1, 12), "Versailles": (1, 0), "Neuilly-sur-Seine": (-1, -24), "Levallois-Perret": (-1, 18), "Saint-Ouen": (1, -8), "Quinze-Vingts": (1, 26)}),
   album="2022 02 Bekah and Dad in Paris and Amsterdam", slug="2022_02_bekah_dad_paris_amsterdam", W=1600, PW=1500, bbox=(-0.8, 7.2, 47.8, 53.2), mode="land", dropt=["2022-02-28T08:51:36"],
   city={"Quinze-Vingts": "Paris", "Neuilly-sur-Seine": "Paris", "Levallois-Perret": "Paris", "Saint-Ouen": "Paris"}, drop=[], tint=["France", "Netherlands"],
   route=["Paris", "Versailles", "Paris", "Amsterdam"], lab={"Paris": (1, -8), "Versailles": (-1, 12), "Amsterdam": (1, 0)},
   sub="Paris - Versailles - Paris (Feb 25-28) - Amsterdam (Mar 1-3, 2022)",
   notes=["Dropped at your request: 1 photo on Feb 28 at 08:51 (no GPS, no camera model).", "Paris includes Neuilly-sur-Seine, Levallois-Perret, Saint-Ouen, Quinze-Vingts on the main map; the zoom panel shows them separately."]),
 "jeff_visit2022": dict(inset=dict(bbox=(4.35, 5.3, 52.05, 52.55), w=900, side="right", lab={"Amsterdam": (1, 4), "Zaandijk": (1, -8), "Utrecht": (-1, 0), "Zandvoort": (1, 6)}),
   album="2022 08 Jeff's Visit", slug="2022_08_jeffs_visit", W=1700, PW=1600, bbox=(1.0, 14.5, 47.8, 56.6), mode="land",
   city={"Zaandijk": "Amsterdam area", "Amsterdam": "Amsterdam area", "Utrecht": "Amsterdam area", "Zandvoort": "Amsterdam area", "Saint-Ouen": "Paris"}, drop=[], tint=["Denmark", "Netherlands", "France"],
   route=["Copenhagen", "Amsterdam area", "Paris"], lab={"Copenhagen": (1, 0), "Amsterdam area": (-1, 0), "Paris": (-1, 0)},
   sub="Copenhagen (Jul 30-31) - Amsterdam area (Aug 1-11) - Paris (Aug 13-15, 2022)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "Amsterdam area includes Zaandijk, Utrecht and Zandvoort; the zoom panel shows them separately."]),
 "back_to_us2022": dict(album="2022 04 Trip back to the US", slug="2022_04_trip_back_to_the_us", W=2400, PW=2300, bbox=(-96.0, 9.0, 33.0, 55.0), mode="land", dropt=["2022-04-17T00:22:54"],
   city={"Oosteinde": "Amsterdam", "Chambersburg": "Shippensburg area (PA)", "Shippensburg": "Shippensburg area (PA)", "Marysville": "Shippensburg area (PA)"}, drop=[],
   fl=True, tint_states=["Wisconsin", "Illinois", "Pennsylvania", "North Carolina"], tint=["Netherlands"],
   route=["Amsterdam", "Shippensburg area (PA)", "West Bend", "Chicago", "Shippensburg area (PA)", "Charlotte"],
   lab={"Amsterdam": (-1, 0), "Shippensburg area (PA)": (1, 8), "West Bend": (1, -10), "Chicago": (1, 10), "Charlotte": (1, 0)},
   sub="Amsterdam - Pennsylvania - West Bend WI - Chicago - Pennsylvania - Charlotte (Mar 28 - Apr 26, 2022)",
   notes=["Dropped at your request: 1 photo on Apr 17 at 00:22 (no GPS).", "Dashed orange outline = no GPS, placed at the nearest geotagged place in time. Shippensburg area includes Chambersburg and Marysville."]),
 "prague2022": dict(album="2022 02 Prague Train Trip w Laura", slug="2022_02_prague_train_trip", W=1700, PW=1600, bbox=(3.0, 16.8, 48.4, 53.6), mode="land",
   city={"Maarssen": "Amsterdam"}, drop=[], tint=["Netherlands", "Germany", "Czech Republic"], route=["Amsterdam", "Prague"], lab={"Amsterdam": (1, 0), "Prague": (1, 0)},
   sub="Amsterdam (Feb 3) - Prague (Feb 4-6, 2022)", notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "Amsterdam includes Maarssen."]),
 "ncl_cruise2022": dict(album="2022 12 07 NCL Cruise Lisbon to New York", slug="2022_12_ncl_cruise_lisbon_new_york", W=2400, PW=2300, bbox=(-84.0, -3.0, 24.0, 45.0), mode="sea", dropt=["2022-12-14T17:32:37", "2022-12-17T09:21:05"],
   city={"Schlusser": "Shippensburg area (PA)", "Shippensburg": "Shippensburg area (PA)", "Graça": "Lisbon (Graca)"}, drop=["2022-12-19"],
   fl=True, tint_states=["Pennsylvania", "Florida", "New York", "New Jersey"], tint=["Portugal"],
   route=["Lisbon (Graca)", "At sea, Dec 14", "New York City", "Shippensburg area (PA)", "Fort Lauderdale"],
   lab={"Lisbon (Graca)": (1, 0), "New York City": (1, -12), "Shippensburg area (PA)": (1, 26), "Fort Lauderdale": (1, 0)},
   sub="Lisbon - Atlantic - New York (Dec 7-16) - Pennsylvania (Dec 18) - Fort Lauderdale (Dec 21, 2022)",
   notes=["Orange dot = no GPS at sea, placed by time (approximate). Dashed orange outline = no GPS, placed by time.", "Dropped at your request: 2 screenshots with no GPS and no camera model (Dec 14 17:32, Dec 17 09:21).", "Dropped at your request: all 6 photos on Dec 19 (Shippensburg). Only 10 photos remain; Dec 18 (Schlusser, PA) and Dec 21 (Fort Lauderdale) are after the cruise."]),
 "ncl_florida2022": dict(inset=dict(bbox=(-82.8, -80.7, 27.9, 29.5), w=900, side="right", lab={"Celebration": (1, -2), "Citrus Ridge": (-1, 14), "Horizon West": (-1, -8), "Tangelo Park": (1, -12), "Williamsburg": (1, 18), "Silver Springs": (1, 0), "Lacoochee": (1, 0), "Groveland": (-1, 0)}),
   album="2022 12 07 NCL Cruise Lisbon to New York to Florida w Family", albums=["2022 12 07 NCL Cruise Lisbon to New York", "2022 12 Family in Florida"], window=("2022-12-22", "2023-01-12"),
   slug="2022_12_ncl_cruise_new_york_florida_family", W=2400, PW=2300, bbox=(-92.0, 8.0, 24.0, 54.0), mode="sea", dropt=["2022-12-14T17:32:37", "2022-12-17T09:21:05"], drop=["2022-12-19"],
   city={"Schlusser": "Shippensburg area (PA)", "Shippensburg": "Shippensburg area (PA)", "Graça": "Lisbon (Graca)", "Celebration": "Orlando area", "Citrus Ridge": "Orlando area", "Horizon West": "Orlando area", "Tangelo Park": "Orlando area", "Williamsburg": "Orlando area", "Groveland": "Orlando area", "Lacoochee": "Orlando area",
         "Folcroft": "Philadelphia", "Aalsmeerderbrug": "Amsterdam"},
   fl=True, tint_states=["Pennsylvania", "Florida", "New York", "New Jersey"], tint=["Portugal", "Netherlands", "Bermuda"],
   cal_places={"Ponta Delgada (Azores)": (-25.67, 37.74, "port"), "Bermuda (Royal Naval Dockyard)": (-64.83, 32.32, "port")}, force_day={"2022-12-14": "Bermuda (Royal Naval Dockyard)"},
   datelabel={"Ponta Delgada (Azores)": "Dec 9 (calendar)", "Bermuda (Royal Naval Dockyard)": "Dec 14 (calendar)"},
   route=["Lisbon (Graca)", "Ponta Delgada (Azores)", "Bermuda (Royal Naval Dockyard)", "New York City", "Shippensburg area (PA)", "Fort Lauderdale", "Orlando area", "Silver Springs", "Orlando area", "Philadelphia", "Amsterdam"],
   lab={"Lisbon (Graca)": (1, 0), "Ponta Delgada (Azores)": (1, 10), "Bermuda (Royal Naval Dockyard)": (1, 10), "New York City": (1, -12), "Shippensburg area (PA)": (-1, 12), "Fort Lauderdale": (1, 12), "Orlando area": (1, 6), "Silver Springs": (1, -12), "Philadelphia": (1, 24), "Amsterdam": (-1, 0)},
   sub="Lisbon - Atlantic - New York (Dec 7-16) - Pennsylvania - Fort Lauderdale - Orlando area - Silver Springs - Philadelphia - Amsterdam (to Jan 12, 2023)",
   notes=["Combines '2022 12 07 NCL Cruise Lisbon to New York' and '2022 12 Family in Florida', plus photos in no album from Dec 22 to Jan 12 (the trip continues to Florida through Jan 12, 2023, your note).", "Grey dots (Ponta Delgada, Bermuda) come from your calendar itinerary (Lisbon Dec 7, Azores Dec 9, Bermuda Dec 14, New York Dec 16), not from photo GPS; the 2 photos with no GPS on Dec 14 are placed in Bermuda. Dashed orange outline = no GPS, placed by time.", "Dropped at your request: 2 screenshots (Dec 14 17:32, Dec 17 09:21) and all 6 photos on Dec 19 (Shippensburg).", "Orlando area includes Celebration, Citrus Ridge, Horizon West, Tangelo Park, Williamsburg (FL), Groveland and Lacoochee on the main map; the zoom panel shows them separately (click a dot there for its geotagged photos).", "Title: 'Florid' in your note read as Florida."]),
 "bcn_cruise2023": dict(album="2023 11 BCN Cruise", slug="2023_11_bcn_cruise", W=1800, PW=1700, bbox=(-11.5, 5.0, 34.5, 43.8), mode="sea", unfix=True,
   city={"El Prat de Llobregat": "Barcelona", "Alboraya": "Valencia", "Cala Reona": "At sea off Cartagena (GPS fix)", "Leça da Palmeira": "Porto (Leixoes)", "Baixa": "Lisbon", "Graça": "Lisbon", "Cadiz": "Seville (Cadiz)"}, drop=[],
   force_day={"2023-11-23": "Porto (Leixoes)", "2023-11-27": "At sea, Nov 27"},
   cal_places={"At sea, Nov 27": (0.0, 37.3, "sea"), "Strait of Gibraltar": (-5.6, 35.9, "via"), "Cape St Vincent": (-9.8, 36.8, "via")}, tint=["Spain", "Portugal"],
   route=["Barcelona", "Valencia", "At sea off Cartagena (GPS fix)", "Málaga", "Strait of Gibraltar", "Cape St Vincent", "Porto (Leixoes)", "Lisbon", "Cape St Vincent", "Seville (Cadiz)", "Strait of Gibraltar", "At sea, Nov 27", "Barcelona"],
   lab={"Barcelona": (1, 0), "Valencia": (1, 6), "At sea off Cartagena (GPS fix)": (1, 14), "Málaga": (1, 18), "Porto (Leixoes)": (-1, 0), "Lisbon": (-1, 4), "Seville (Cadiz)": (-1, 14)},
   sub="Round trip from Barcelona (Nov 18-28, 2023): Valencia - Malaga - Porto - Lisbon - Seville (Cadiz) - Barcelona",
   notes=["Itinerary from your cruise sheet: Nov 18 Barcelona, Nov 19 Valencia, Nov 20 at sea, Nov 21 Malaga, Nov 22 at sea, Nov 23-24 Porto (Leixoes), Nov 25 Lisbon, Nov 26 Seville (Cadiz), Nov 27 at sea, Nov 28 Barcelona (6 AM).", "The Charlotte Speedway trip (Dec 5-6) is a separate trip and is not on this map.", "Orange dots = no GPS at sea, placed by time (approximate); the Nov 27 sea dot is placed from the itinerary. Dashed orange outline = no GPS, placed by time.", "3 photos with GPS but no country are treated as no-GPS and placed by time. The Nov 20 'Cartagena (Cala Reona)' GPS fix is the ship at sea; the 3 no-GPS photos on Nov 23 are placed at Porto (arrival 8 AM).", "Barcelona includes El Prat (airport, Nov 18 and Nov 28); Lisbon includes Baixa and Graca."]),
 "us_visit2021": dict(album="2021 11 Cross country train trip w Jeff", albums=["2021 11 Visit back to the US"], slug="2021_11_cross_country_train_trip_w_jeff", W=2300, PW=2200, bbox=(-121.5, -69.5, 26.5, 43.2), mode="land",
   city={"Muscoy": "Los Angeles area", "Los Angeles": "Los Angeles area", "Huntington Park": "Los Angeles area", "Monterey Park": "Los Angeles area", "Dana Point": "San Clemente / Dana Point", "San Clemente": "San Clemente / Dana Point",
         "Montrose": "Fort Madison (Iowa)", "Fort Madison": "Fort Madison (Iowa)", "Springer": "Las Vegas (NM)", "Las Vegas": "Las Vegas (NM)", "Highland Meadows": "Albuquerque",
         "Scotland": "Shippensburg area (PA / MD)", "Funkstown": "Shippensburg area (PA / MD)", "Hagerstown": "Shippensburg area (PA / MD)", "Shippensburg": "Shippensburg area (PA / MD)", "Soudersburg": "Lancaster County (PA)", "Lampeter": "Lancaster County (PA)"},
   nocity="Las Vegas (NM)", drop=[], fl=True, tint_states=["Florida", "North Carolina", "Illinois", "Iowa", "Colorado", "New Mexico", "Arizona", "California", "Maryland", "Pennsylvania"],
   route=["Lacoochee", "Charlotte", "Chicago", "Fort Madison (Iowa)", "Lamar", "Raton", "Las Vegas (NM)", "Albuquerque", "Holbrook", "Los Angeles area", "San Clemente / Dana Point", "Los Angeles area", "Shippensburg area (PA / MD)", "Lancaster County (PA)", "Shippensburg area (PA / MD)"],
   lab={"Lacoochee": (1, 0), "Charlotte": (1, 0), "Chicago": (-1, -8), "Fort Madison (Iowa)": (-1, -8), "Lamar": (1, -8), "Raton": (-1, -10), "Las Vegas (NM)": (-1, 4), "Albuquerque": (-1, 14), "Holbrook": (-1, 6), "Los Angeles area": (1, -10), "San Clemente / Dana Point": (1, 12), "Shippensburg area (PA / MD)": (-1, -8), "Lancaster County (PA)": (1, 12)},
   sub="Florida - Charlotte - Chicago - New Mexico - Los Angeles (Nov 24-28) - Pennsylvania (Nov 13 - Dec 6, 2021)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "The trip west is shown as straight legs between the photo places (no photos between them). Title changed at your request (the album is still named '2021 11 Visit back to the US').", "Los Angeles area includes Muscoy, Huntington Park, Monterey Park; San Clemente includes Dana Point; Las Vegas (NM) includes Springer and one GPS fix with no place name; Albuquerque includes Highland Meadows; Shippensburg area includes Scotland (PA), Funkstown and Hagerstown (MD); Lancaster County = Soudersburg and Lampeter."]),
 "msc2026": dict(inset=dict(bbox=(-16.7, -13.2, 27.55, 29.25), w=1000, side="right", lab={"Las Palmas de Gran Canaria": (1, 8), "Santa Cruz de Tenerife": (1, -12), "Arrecife": (-1, -10), "Puerto del Rosario": (-1, 8)}),
   album="2026 04 - MSC Cruise Canaries, Madeira, Morocco", slug="2026_04_msc_cruise_canaries_madeira_morocco", W=1700, PW=1600, bbox=(-19.5, 4.5, 26.5, 43.5), mode="sea", unfix=True,
   dropid=["efe91c70-e395-4acc-9ee4-82d88fa28008", "dd86842d-e8ad-4960-9d88-2b5b02fdec04"],
   city={"El Prat de Llobregat": "Barcelona", "Santa Luzia": "Funchal (Santa Luzia)", "Tarifa": "Tarifa (Strait of Gibraltar)"}, drop=[], tint=["Spain", "Portugal", "Morocco"],
   route=["Las Palmas de Gran Canaria", "Funchal (Santa Luzia)", "Santa Cruz de Tenerife", "Arrecife", "Puerto del Rosario", "At sea, Apr 15", "Casablanca", "Tarifa (Strait of Gibraltar)", "Barcelona"],
   lab={"Las Palmas de Gran Canaria": (1, 12), "Funchal (Santa Luzia)": (1, 0), "Santa Cruz de Tenerife": None, "Arrecife": None, "Puerto del Rosario": None, "Casablanca": (-1, 0), "Tarifa (Strait of Gibraltar)": (-1, 6), "Barcelona": (-1, 0)},
   sub="Las Palmas - Funchal - Tenerife - Lanzarote - Fuerteventura - Casablanca - Strait of Gibraltar - Barcelona (Apr 10-18, 2026)",
   notes=["Orange dot = no GPS at sea, placed by time (approximate). Dashed orange outline = no GPS, placed by time.", "8 photos with GPS but no country (Apr 15, 17, 18) are treated as no-GPS and placed by time.", "The Canary Islands stops (Gran Canaria, Tenerife, Lanzarote, Fuerteventura) are unlabelled on the main map and named in the zoom panel (click a dot there for its geotagged photos).", "Barcelona includes El Prat (airport, Apr 18).", "Dropped at your request: 2 photos (a screenshot on Apr 18 and a photo on Apr 10)."]),
 "ri2026": dict(inset=dict(bbox=(-71.85, -70.95, 41.6, 42.45), w=800, side="right", lab={"Westborough": (1, 0), "Johnston": (1, 6), "Providence": (1, -6), "Woonsocket": (1, -4), "Cranston": (1, 12), "West Warwick": (-1, 8), "Bellingham": (-1, 0), "Jeffries Point": (-1, 0)}),
   album="2026 07 - Rhode Island w Laura", slug="2026_07_rhode_island_w_laura", W=1500, PW=1400, bbox=(-73.8, -69.2, 40.6, 43.4), mode="land", dropid=["55390b1c-a90d-4a8e-a9a9-2fb43f868ea0"],
   city={"Westborough": "Westborough / Bellingham (MA)", "Bellingham": "Westborough / Bellingham (MA)", "Johnston": "Providence area (RI)", "Providence": "Providence area (RI)", "Woonsocket": "Providence area (RI)", "Cranston": "Providence area (RI)", "West Warwick": "Providence area (RI)", "Jeffries Point": "Boston (East Boston)"},
   drop=[], fl=True, tint_states=["Rhode Island", "Massachusetts"], route=["Westborough / Bellingham (MA)", "Providence area (RI)", "Westborough / Bellingham (MA)", "Boston (East Boston)"],
   lab={"Westborough / Bellingham (MA)": (-1, -8), "Providence area (RI)": (-1, 8), "Boston (East Boston)": (1, 0)},
   sub="Westborough MA - Rhode Island (Providence, Woonsocket, Cranston, West Warwick) (Jul 7-13, 2026)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "The zoom panel shows the Rhode Island and Massachusetts places separately (click a dot there for its geotagged photos); the main map merges them.", "Dropped at your request: 1 photo (Jul 13, East Boston), which was the only Boston photo."]),
}[TRIP]
TITLE = CFG["album"]; DL = os.path.expanduser("~/Downloads")
SC = "/private/tmp/claude-501/s/322409132559/scratchpad"; os.makedirs(f"{SC}/pngs", exist_ok=True)
PNG = f"{SC}/pngs/trip_{CFG['slug']}_map_{VER}.png"; HTML = f"{DL}/trip_{CFG['slug']}_interactive_{VER}.html"   # the map PNG is only a temp file (it is embedded in the HTML), not written to Downloads
for f in (HTML,):
    if os.path.exists(f): sys.exit("exists, pick a new version: " + f)
SC = "/private/tmp/claude-501/s/322409132559/scratchpad"; THUMBDIRS = [f"{SC}/thumbs2019", f"{SC}/thumbs2018", f"{SC}/thumbs2026", os.path.join(CA, "thumbs")]
_albums = json.load(open(f"{CA}/albums.json"))
al = dict(assetIds=sorted({i for n_ in CFG.get("albums", [CFG["album"]]) for a in _albums if a["name"] == n_ for i in a["assetIds"]}))   # CFG albums=[..] merges several albums
S = {s["id"]: s for s in json.load(open(f"{CA}/assets.json"))}
if CFG.get("window"):   # window=(START, END): also add photos in that date range that are in NO album
    _inal = {i for a in _albums for i in a["assetIds"]}
    al["assetIds"] = sorted(set(al["assetIds"]) | {i for i, x in S.items() if CFG["window"][0] <= x["t"][:10] <= CFG["window"][1] and i not in _inal})
P = sorted((S[i] for i in al["assetIds"] if i in S), key=lambda s: s["t"])
if CFG.get("unfix"):
    for s in P:
        if s["lat"] is not None and not s["country"]: s["lat"] = s["lon"] = None
dropped = [s for s in P if s["t"][:10] in CFG["drop"] or s["fn"] in CFG.get("dropfn", []) or s["t"][:19] in CFG.get("dropt", []) or s["city"] in CFG.get("dropcity", []) or s["id"] in CFG.get("dropid", [])]; P = [s for s in P if s not in dropped]; print("dropped", len(dropped))
T = lambda s: dtm.datetime.fromisoformat(s["t"][:19])
for s in P: s["k"] = (CFG["city"].get(s["city"] or CFG.get("nocity", "At sea (GPS fix)"), s["city"] or CFG.get("nocity", "At sea (GPS fix)")) if s["lat"] is not None else None)   # GPS fix with no city name (at sea) -> "At sea (GPS fix)"
assert all(s["k"] for s in P if s["lat"] is not None), [s for s in P if s["lat"] is not None and not s["k"]]
G = [s for s in P if s["k"]]; gt = [T(s) for s in G]
POS = {}
for k in {s["k"] for s in G}:
    m = [s for s in G if s["k"] == k]; POS[k] = (sum(s["lon"] for s in m)/len(m), sum(s["lat"] for s in m)/len(m))
items = collections.defaultdict(list); sea = set()
def nb(t):
    i = bisect.bisect(gt, t); c = [j for j in (i-1, i) if 0 <= j < len(G)]
    j = min(c, key=lambda j: abs(gt[j]-t)); return G[j], abs(gt[j]-t).total_seconds()/3600
FORCE = {i: pl for nm_, pl in CFG.get("force_album", {}).items() for a_ in _albums if a_["name"] == nm_ for i in a_["assetIds"]}   # force_album={"ALBUM": "Place"}: its no-GPS photos go to Place
for s in P:
    if s["k"]: items[s["k"]].append([s["id"], s["t"][:19], s["type"], 0, 0]); continue
    if s["id"] in FORCE: items[FORCE[s["id"]]].append([s["id"], s["t"][:19], s["type"], 1, 0]); continue
    if s["t"][:10] in CFG.get("force_day", {}): items[CFG["force_day"][s["t"][:10]]].append([s["id"], s["t"][:19], s["type"], 1, 0]); continue   # force_day={"YYYY-MM-DD": "Place"}: that day's no-GPS photos go to Place
    t = T(s); same = [g for g in G if g["t"][:10] == s["t"][:10]]
    if same:
        n = min(same, key=lambda g: abs(T(g)-t)); items[n["k"]].append([s["id"], s["t"][:19], s["type"], 1, round(abs(T(n)-t).total_seconds()/3600, 1)]); continue
    n, gap = nb(t); i = bisect.bisect(gt, t)
    if CFG.get("home") and CFG["mode"] == "land": items[CFG["home"]].append([s["id"], s["t"][:19], s["type"], 1, round(gap, 1)]); continue
    if CFG["mode"] == "sea" and gap > 6 and 0 < i < len(G):
        a, b = G[i-1], G[i]; f = (t-gt[i-1]).total_seconds()/(gt[i]-gt[i-1]).total_seconds(); dd = dtm.date.fromisoformat(s["t"][:10])
        kk = f"At sea, {dd.strftime('%b')} {dd.day}"; sea.add(kk)
        POS[kk] = (POS[a["k"]][0]+f*(POS[b["k"]][0]-POS[a["k"]][0]), POS[a["k"]][1]+f*(POS[b["k"]][1]-POS[a["k"]][1])); items[kk].append([s["id"], s["t"][:19], s["type"], 1, round(gap, 1)])
    else: items[n["k"]].append([s["id"], s["t"][:19], s["type"], 1, round(gap, 1)])
CALP = set(); VIA = set()   # cal_places={name: (lon, lat, "port"|"sea")}: places known only from the calendar (no photos); drawn grey (port) or orange (sea)
for nm_, (lo_, la_, kind_) in CFG.get("cal_places", {}).items():
    POS[nm_] = (lo_, la_); items.setdefault(nm_, []); CALP.add(nm_)
    if kind_ == "sea": sea.add(nm_)
    if kind_ == "via": VIA.add(nm_)   # "via": route waypoint only (no dot, no label)
# ---- geometry
cj = json.load(open(f"{HERE}/geo/ne_50m_admin_0_countries.geojson"))
sj = json.load(open(f"{HERE}/geo/ne_50m_admin_1_states_provinces.geojson")) if CFG.get("fl") else None
def polys(g): return g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
def inpoly(x, y, ring):
    c = False; j = len(ring)-1
    for i in range(len(ring)):
        xi, yi = ring[i][:2]; xj, yj = ring[j][:2]
        if (yi > y) != (yj > y) and x < (xj-xi)*(y-yi)/(yj-yi)+xi: c = not c
        j = i
    return c
pts = [(x["lon"], x["lat"]) for x in G]
def hit(f): return any(inpoly(lo, la, p[0]) for p in polys(f["geometry"]) for lo, la in pts)
vis_c = {f["properties"]["NAME"] for f in cj["features"] if hit(f)}
if sj: vis_c.discard("United States of America"); vis_s = {f["properties"]["name"] for f in sj["features"] if f["properties"]["admin"] == "United States of America" and hit(f)} | set(CFG.get("tint_states", ["Florida"]))
vis_c |= set(CFG.get("tint", []))   # coastal points can miss the 50m polygons (Spain, Portugal/Azores)
print("visited", sorted(vis_c))
SS = 2; W = CFG["W"]; lo0, lo1, la0, la1 = CFG["bbox"]; kx = math.cos(math.radians((la0+la1)/2)); sc = CFG["PW"]/((lo1-lo0)*kx)
_side = bool(CFG.get("inset")) and CFG["inset"].get("side") == "right"   # inset side="right": inset panel sits to the right of the map panel (wider image)
if _side: W = CFG["PW"]+CFG["inset"]["w"]+150
PX, PY, PH = (50 if _side else (W-CFG["PW"])//2), 170, int((la1-la0)*sc); H = PY+PH+30
def prj(lo, la): return (PX+(lo-lo0)*kx*sc, PY+(la1-la)*sc)
im = Image.new("RGB", (W*SS, H*SS), "#eef2f5"); d = ImageDraw.Draw(im)
sub = Image.new("RGB", (CFG["PW"]*SS, PH*SS), "#dfeaf2"); sd = ImageDraw.Draw(sub)
def draw(feats, name, vis):
    for f in feats:
        v = name(f) in vis
        for pg in polys(f["geometry"]):
            for ri, ring in enumerate(pg):
                xy = [((prj(x, y)[0]-PX)*SS, (prj(x, y)[1]-PY)*SS) for x, y, *_ in ring]
                if max(q[0] for q in xy) < 0 or min(q[0] for q in xy) > CFG["PW"]*SS or max(q[1] for q in xy) < 0 or min(q[1] for q in xy) > PH*SS: continue
                sd.polygon(xy, fill=("#f4e3b0" if v else "#f1efe9") if ri == 0 else "#dfeaf2", outline="#c9a85a" if v else "#b9b2a3")
draw(cj["features"], lambda f: f["properties"]["NAME"], vis_c)
if sj: draw([f for f in sj["features"] if f["properties"]["admin"] == "United States of America"], lambda f: f["properties"]["name"], vis_s)
im.paste(sub, (PX*SS, PY*SS)); d.rectangle([PX*SS, PY*SS, (PX+CFG["PW"])*SS, (PY+PH)*SS], outline="#9fb3c2", width=2*SS)
F = "/System/Library/Fonts/Helvetica.ttc"; fo = lambda s: ImageFont.truetype(F, int(s*SS))
xy = lambda k: tuple(v*SS for v in prj(*POS[k])); RED = "#a93226"
def dash(path):
    cum = 0
    for u in range(len(path)-1):
        if (cum/SS) % 22 < 13: d.line([path[u], path[u+1]], fill=RED, width=3*SS)
        cum += math.hypot(path[u+1][0]-path[u][0], path[u+1][1]-path[u][1])
def arrowhead(a, b):
    ang = math.atan2(b[1]-a[1], b[0]-a[0]); L = 13*SS
    d.polygon([b, (b[0]-L*math.cos(ang-.45), b[1]-L*math.sin(ang-.45)), (b[0]-L*math.cos(ang+.45), b[1]-L*math.sin(ang+.45))], fill=RED)
def seg(p, q, off):
    mx, my = (p[0]+q[0])/2, (p[1]+q[1])/2; dx, dy = q[0]-p[0], q[1]-p[1]; L = math.hypot(dx, dy) or 1
    c = (mx-dy/L*off*L, my+dx/L*off*L)
    path = [((1-t)**2*p[0]+2*(1-t)*t*c[0]+t*t*q[0], (1-t)**2*p[1]+2*(1-t)*t*c[1]+t*t*q[1]) for t in [i/300 for i in range(301)]]   # fine sampling: a coarse path aliased with the dash pattern on long routes
    dash(path); arrowhead(path[170], path[190])
R = [r for r in CFG["route"] if r in POS]
for a, b in zip(R, R[1:]): seg(xy(a), xy(b), CFG.get("arc", {}).get((a, b), 0.07))   # arc={(from, to): bulge}: a bigger bulge keeps a return leg off the outbound line
cnt = {k: len(v) for k, v in items.items()}; rad = lambda k: 5+math.sqrt(cnt[k])*1.6
for k in POS:
    if k in VIA: continue
    x, y = xy(k); r = rad(k)*SS; d.ellipse([x-r, y-r, x+r, y+r], fill=("#e67e22" if k in sea else ("#5d6d7e" if k in CALP else "#c0392b")), outline="white", width=2*SS)
# Trip dates leave out strays (e.g. a picture edited years later); the photos themselves stay on the page.
MID = dtm.date.fromisoformat(P[len(P)//2]["t"][:10])
def intrip(x): return abs((dtm.date.fromisoformat(x[:10])-MID).days) <= 30
SPAN = [s["t"][:10] for s in P if intrip(s["t"])]
def datelabel(dates):
    dates = [x for x in dates if intrip(x)] or dates
    ds = sorted(dtm.date.fromisoformat(x) for x in dates); runs = []
    for z in ds:
        if runs and (z-runs[-1][1]).days <= 1: runs[-1][1] = z
        else: runs.append([z, z])
    def one(r):
        a, b = r; f = lambda z: z.strftime("%b ")+str(z.day)
        if a == b: return f(a)
        return f"{a.strftime('%b')} {a.day} - {b.day}" if a.month == b.month else f(a)+" - "+f(b)
    p = [one(r) for r in runs]; return p[0] if len(p) == 1 else ", ".join(p[:-1])+" & "+p[-1]
for k in POS:
    if k in sea or k in VIA: continue
    if k in CFG["lab"] and CFG["lab"][k] is None: continue   # lab[k]=None: no label on the main map (e.g. detail is in the inset)
    x, y = xy(k); r = (rad(k)+3)*SS; sd_, dy = CFG["lab"].get(k, (1, 0)); sub_ = CFG.get("datelabel", {}).get(k) or datelabel(sorted({s["t"][:10] for s in G if s["k"] == k}))   # datelabel={place: text} overrides the photo dates
    fs = 20; w = max(d.textlength(k, font=fo(fs)), d.textlength(sub_, font=fo(fs-5)))
    tx = x+r+4*SS if sd_ > 0 else x-r-w-4*SS
    d.text((tx, y+(dy-fs*.8)*SS), k, font=fo(fs), fill="#222", stroke_width=SS, stroke_fill="white")
    d.text((tx, y+(dy+fs*.3)*SS), sub_, font=fo(fs-5), fill="#666", stroke_width=SS, stroke_fill="white")
INS = []
if CFG.get("inset"):   # zoomed inset: raw (unmerged) geotag places inside CFG["inset"]["bbox"], drawn bottom-right/left of the map panel
    I = CFG["inset"]; ilo0, ilo1, ila0, ila1 = I["bbox"]; ikx = math.cos(math.radians((ila0+ila1)/2)); IW = I["w"]; isc = IW/((ilo1-ilo0)*ikx); IH = int((ila1-ila0)*isc)
    if IH > PH: IW = int(IW*PH/IH); isc = IW/((ilo1-ilo0)*ikx); IH = int((ila1-ila0)*isc)   # never taller than the map panel
    ix0 = PX+CFG["PW"]-IW-20 if I.get("pos", "br")[1] == "r" else PX+20; iy0 = PY+PH-IH-20 if I.get("pos", "br")[0] == "b" else PY+20
    if I.get("pos", "br")[1:] == "c": ix0 = PX+(CFG["PW"]-IW)//2   # pos "bc"/"tc": centred
    if _side: ix0, iy0 = PX+CFG["PW"]+50, PY
    iprj = lambda lo, la: ((lo-ilo0)*ikx*isc, (ila1-la)*isc)
    ii = Image.new("RGB", (IW*SS, IH*SS), "#dfeaf2"); idr = ImageDraw.Draw(ii)
    for f in cj["features"]:
        v = f["properties"]["NAME"] in vis_c
        for pg in polys(f["geometry"]):
            for ri, ring in enumerate(pg):
                idr.polygon([(iprj(x, y)[0]*SS, iprj(x, y)[1]*SS) for x, y, *_ in ring], fill=("#f4e3b0" if v else "#f1efe9") if ri == 0 else "#dfeaf2", outline="#c9a85a" if v else "#b9b2a3")
    if sj:   # US state outlines in the inset too (the countries layer has no state borders)
        for f in sj["features"]:
            if f["properties"]["admin"] != "United States of America": continue
            v = f["properties"]["name"] in vis_s
            for pg in polys(f["geometry"]):
                for ri, ring in enumerate(pg):
                    idr.polygon([(iprj(x, y)[0]*SS, iprj(x, y)[1]*SS) for x, y, *_ in ring], fill=("#f4e3b0" if v else "#f1efe9") if ri == 0 else "#dfeaf2", outline="#c9a85a" if v else "#b9b2a3")
    raw = collections.defaultdict(list)
    for x in G:
        if ilo0 <= x["lon"] <= ilo1 and ila0 <= x["lat"] <= ila1: raw[x["city"]].append(x)
    for nm, m in raw.items():
        lo = sum(x["lon"] for x in m)/len(m); la = sum(x["lat"] for x in m)/len(m); cx, cy = iprj(lo, la); r = (5+math.sqrt(len(m))*1.6)*SS
        INS.append((nm, (ix0+cx)/W, (iy0+cy)/H, 5+math.sqrt(len(m))*1.6+5, sorted(([x["id"], x["t"][:19], x["type"], 0, 0] for x in m), key=lambda i: i[1])))
        cx *= SS; cy *= SS
        idr.ellipse([cx-r, cy-r, cx+r, cy+r], fill="#c0392b", outline="white", width=2*SS)
        sd_, dy = I.get("lab", {}).get(nm, (1, 0)); fs = 16; lab = f"{nm} ({len(m)})"; w = idr.textlength(lab, font=fo(fs))
        tx = cx+r+4*SS if sd_ > 0 else cx-r-w-4*SS
        idr.text((tx, cy+(dy-fs*.5)*SS), lab, font=fo(fs), fill="#222", stroke_width=SS, stroke_fill="white")
    idr.text((8*SS, 6*SS), "Zoomed in (geotagged photos per place)", font=fo(13), fill="#555", stroke_width=SS, stroke_fill="white")
    # outline of the zoomed area on the main map + connectors
    a = prj(ilo0, ila1); b = prj(ilo1, ila0); box = [a[0]*SS, a[1]*SS, b[0]*SS, b[1]*SS]
    for (px_, py_), (qx_, qy_) in [((box[0], box[1]), (ix0*SS, iy0*SS)), ((box[2], box[3]), ((ix0+IW)*SS, (iy0+IH)*SS))]:
        d.line([(px_, py_), (qx_, qy_)], fill="#7a8b99", width=SS)
    im.paste(ii, (ix0*SS, iy0*SS)); d.rectangle(box, outline="#34495e", width=2*SS); d.rectangle([ix0*SS, iy0*SS, (ix0+IW)*SS, (iy0+IH)*SS], outline="#34495e", width=2*SS)
ng = len(G); npl = sum(1 for k in items for it in items[k] if it[3])
d.text((40*SS, 28*SS), TITLE, font=fo(54), fill="#222")
d.text((42*SS, 92*SS), f"{SPAN[0]} to {SPAN[-1]}   -   {ng} geotagged photos + {npl} placed by time   -   dot size = photo count", font=fo(20), fill="#555")
d.text((42*SS, 122*SS), CFG["sub"], font=fo(16), fill="#777")
im.resize((W, H), Image.LANCZOS).save(PNG); print(PNG)
# ---- page
groups = {}
for k in items:
    if not items[k]: continue   # calendar-only places have no photos
    x, y = xy(k); groups[k] = dict(name=k if k not in sea else k+" (no GPS, placed by time)", dots=[dict(x=x/SS/W, y=y/SS/H, r=rad(k)+5)], items=sorted(items[k], key=lambda i: i[1]))
for nm, fx, fy, fr, its in INS: groups[nm+" (zoomed view, geotagged photos only)"] = dict(name=nm+" - geotagged photos only", dots=[dict(x=fx, y=fy, r=fr)], items=its)
D = dict(w=W, h=H, start=SPAN[0], end=SPAN[-1], n=ng, placed=npl, unplaced=0, groups=groups)
sess = requests.Session(); sess.headers["x-api-key"] = open(os.path.expanduser("~/.config/immich/tools.key")).read().strip(); BASE = "http://workbenchunix:2283"
def thumb(i):
    raw = None
    for td in THUMBDIRS:
        f = f"{td}/{i}.img"
        if os.path.exists(f): raw = open(f, "rb").read(); break
    if raw is None:
        r = sess.get(f"{BASE}/api/assets/{i}/thumbnail", params={"size": "thumbnail", "edited": "true"}, timeout=60); r.raise_for_status()
        os.makedirs(THUMBDIRS[0], exist_ok=True); open(f"{THUMBDIRS[0]}/{i}.img", "wb").write(r.content); raw = r.content; time.sleep(.15)
    t = Image.open(io.BytesIO(raw)).convert("RGB"); t.thumbnail((240, 240)); b = io.BytesIO(); t.save(b, "JPEG", quality=72); return base64.b64encode(b.getvalue()).decode()
th = {it[0]: thumb(it[0]) for g in groups.values() for it in g["items"]}; print("thumbs", len(th))
payload = dict(D, thumbs=th, immich=BASE)
html = open(os.path.join(HERE, "trip_page_template.html")).read()
html = html.replace("PNG__", base64.b64encode(open(PNG, "rb").read()).decode()).replace("TITLE__", TITLE).replace("AR__", str(round(W/H, 4))).replace("NOTES__", "".join("<li>"+_h.escape(n)+"</li>" for n in CFG["notes"]))
html = html.replace("</script></body>", '</script><script id="d" type="application/json">'+json.dumps(payload).replace("</", "<\\/")+"</script></body>")
i = html.index('<script>const D='); j = html.index('<script id="d"'); k = html.index("</script>", j)+9
html = html[:i]+html[j:k]+html[i:j]+html[k:]
open(HTML, "w").write(html); print(HTML, round(len(html)/1e6, 1), "MB")
