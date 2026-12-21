#!/usr/bin/env python
"""Generic one-panel trip map + clickable page for an existing Immich album (from trip_2026_10.py, which has the two-panel version).
usage: trip_build.py TRIP VERSION      TRIP in: germany2019 spain2019 cruise2019 cruise2018a cruise2018b australia2017 prague2017 italy2016 bekah2015 cruise2015 suriname2015 oregon2015 california2014 donovan2014 nltrain2014 suriname2014 london_brussels2012 cruise2012 london_amsterdam2012 williamsburg2012 chicago2011 cruise2011 ri2011
CFG key home=PLACE: no-GPS photos on a day with no geotagged photo go to PLACE (land trips) instead of the nearest geotag in time
CFG keys: dropfn=[filenames to drop], unfix=True blanks GPS that has no country (stale fixes) so the photo is placed by time
Read-only. Photo list from ../album_survey/cache (no refetch); GETs only thumbnails not already on disk, one at a time.
Writes ~/Downloads/trip_<slug>_{map,interactive}_<VERSION>.{png,html}; refuses to overwrite.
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
 "suriname2015": dict(inset=dict(bbox=(-55.32, -55.07, 5.74, 5.86), w=370, pos="tr", lab={"Meerzorg": (1, 0), "Paramaribo": (-1, -8), "Lelydorp": (1, 0)}), album="2015 12 Trip to Suriname", slug="2015_12_suriname", W=1600, PW=1500, bbox=(-58.6, -52.4, 1.6, 6.6), mode="land",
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
 "suriname2014": dict(inset=dict(bbox=(-55.20, -55.12, 5.80, 5.86), w=370, pos="tr", lab={"Meerzorg": (1, 6), "Paramaribo": (1, -6)}), album="2014 12 - Dennis' trip to Suriname", slug="2014_12_suriname", W=1600, PW=1500, bbox=(-58.6, -52.4, 1.6, 6.6), mode="land",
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
 "ri2011": dict(inset=dict(bbox=(-71.75, -71.25, 41.65, 42.05), w=440, pos="br", lab={"Cranston": (1, 8), "West Warwick": (-1, 8), "Providence": (1, -8), "North Smithfield": (1, 0)}),
   album="2011 06 Road trip to RI w Martha", window=("2011-06-21", "2011-06-25"), slug="2011_06_road_trip_rhode_island", W=1500, PW=1400, bbox=(-74.4, -70.4, 40.5, 42.4), mode="land",
   city={"Riverside": "Riverside (Greenwich, CT)", "West Warwick": "Cranston"}, drop=["2011-06-25"], fl=True, tint_states=["Rhode Island", "Connecticut"],
   route=["Riverside (Greenwich, CT)", "Cranston", "Providence", "North Smithfield"], lab={"Riverside (Greenwich, CT)": (-1, 0), "Cranston": (1, 12), "Providence": (1, -6), "North Smithfield": (1, -4)},
   sub="Riverside CT (Jun 21) - Cranston RI (Jun 21-22) - Providence (Jun 23) - North Smithfield (Jun 23, 2011)",
   notes=["Dashed orange outline = no GPS, placed at the nearest geotagged place in time.", "Dropped: Jun 25 (3 photos in San Francisco and 1 with no GPS). Jun 23 (Providence, North Smithfield) is back in.", "Includes photos that are in no album (Jun 21-22). Cranston includes West Warwick on the main map; the inset shows them separately (click an inset dot for its geotagged photos)."]),
}[TRIP]
TITLE = CFG["album"]; DL = os.path.expanduser("~/Downloads")
PNG = f"{DL}/trip_{CFG['slug']}_map_{VER}.png"; HTML = f"{DL}/trip_{CFG['slug']}_interactive_{VER}.html"
for f in (PNG, HTML):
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
dropped = [s for s in P if s["t"][:10] in CFG["drop"] or s["fn"] in CFG.get("dropfn", []) or s["t"][:19] in CFG.get("dropt", []) or s["city"] in CFG.get("dropcity", [])]; P = [s for s in P if s not in dropped]; print("dropped", len(dropped))
T = lambda s: dtm.datetime.fromisoformat(s["t"][:19])
for s in P: s["k"] = (CFG["city"].get(s["city"], s["city"]) if s["lat"] is not None else None)
assert all(s["k"] for s in P if s["lat"] is not None), [s for s in P if s["lat"] is not None and not s["k"]]
G = [s for s in P if s["k"]]; gt = [T(s) for s in G]
POS = {}
for k in {s["k"] for s in G}:
    m = [s for s in G if s["k"] == k]; POS[k] = (sum(s["lon"] for s in m)/len(m), sum(s["lat"] for s in m)/len(m))
items = collections.defaultdict(list); sea = set()
def nb(t):
    i = bisect.bisect(gt, t); c = [j for j in (i-1, i) if 0 <= j < len(G)]
    j = min(c, key=lambda j: abs(gt[j]-t)); return G[j], abs(gt[j]-t).total_seconds()/3600
for s in P:
    if s["k"]: items[s["k"]].append([s["id"], s["t"][:19], s["type"], 0, 0]); continue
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
PX, PY, PH = (W-CFG["PW"])//2, 170, int((la1-la0)*sc); H = PY+PH+30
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
    path = [((1-t)**2*p[0]+2*(1-t)*t*c[0]+t*t*q[0], (1-t)**2*p[1]+2*(1-t)*t*c[1]+t*t*q[1]) for t in [i/60 for i in range(61)]]
    dash(path); arrowhead(path[34], path[38])
R = [r for r in CFG["route"] if r in POS]
for a, b in zip(R, R[1:]): seg(xy(a), xy(b), 0.07)
cnt = {k: len(v) for k, v in items.items()}; rad = lambda k: 5+math.sqrt(cnt[k])*1.6
for k in POS:
    x, y = xy(k); r = rad(k)*SS; d.ellipse([x-r, y-r, x+r, y+r], fill="#c0392b" if k not in sea else "#e67e22", outline="white", width=2*SS)
def datelabel(dates):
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
    if k in sea: continue
    x, y = xy(k); r = (rad(k)+3)*SS; sd_, dy = CFG["lab"].get(k, (1, 0)); sub_ = datelabel(sorted({s["t"][:10] for s in G if s["k"] == k}))
    fs = 20; w = max(d.textlength(k, font=fo(fs)), d.textlength(sub_, font=fo(fs-5)))
    tx = x+r+4*SS if sd_ > 0 else x-r-w-4*SS
    d.text((tx, y+(dy-fs*.8)*SS), k, font=fo(fs), fill="#222", stroke_width=SS, stroke_fill="white")
    d.text((tx, y+(dy+fs*.3)*SS), sub_, font=fo(fs-5), fill="#666", stroke_width=SS, stroke_fill="white")
INS = []
if CFG.get("inset"):   # zoomed inset: raw (unmerged) geotag places inside CFG["inset"]["bbox"], drawn bottom-right/left of the map panel
    I = CFG["inset"]; ilo0, ilo1, ila0, ila1 = I["bbox"]; ikx = math.cos(math.radians((ila0+ila1)/2)); IW = I["w"]; isc = IW/((ilo1-ilo0)*ikx); IH = int((ila1-ila0)*isc)
    ix0 = PX+CFG["PW"]-IW-20 if I.get("pos", "br")[1] == "r" else PX+20; iy0 = PY+PH-IH-20 if I.get("pos", "br")[0] == "b" else PY+20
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
d.text((42*SS, 92*SS), f"{P[0]['t'][:10]} to {P[-1]['t'][:10]}   -   {ng} geotagged photos + {npl} placed by time   -   dot size = photo count", font=fo(20), fill="#555")
d.text((42*SS, 122*SS), CFG["sub"], font=fo(16), fill="#777")
im.resize((W, H), Image.LANCZOS).save(PNG); print(PNG)
# ---- page
groups = {}
for k in items:
    x, y = xy(k); groups[k] = dict(name=k if k not in sea else k+" (no GPS, placed by time)", dots=[dict(x=x/SS/W, y=y/SS/H, r=rad(k)+5)], items=sorted(items[k], key=lambda i: i[1]))
for nm, fx, fy, fr, its in INS: groups[nm+" (zoomed view, geotagged photos only)"] = dict(name=nm+" - geotagged photos only", dots=[dict(x=fx, y=fy, r=fr)], items=its)
D = dict(w=W, h=H, start=P[0]["t"][:10], end=P[-1]["t"][:10], n=ng, placed=npl, unplaced=0, groups=groups)
sess = requests.Session(); sess.headers["x-api-key"] = open(os.path.expanduser("~/.config/immich/tools.key")).read().strip(); BASE = "http://workbenchunix:2283"
def thumb(i):
    raw = None
    for td in THUMBDIRS:
        f = f"{td}/{i}.img"
        if os.path.exists(f): raw = open(f, "rb").read(); break
    if raw is None:
        r = sess.get(f"{BASE}/api/assets/{i}/thumbnail", params={"size": "thumbnail"}, timeout=60); r.raise_for_status()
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
