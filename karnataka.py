"""Karnataka reference data.

* DISTRICTS - all 31 districts with their headquarters and main towns. Used for
  city suggestions and to group donors by district (e.g. the Mysuru forecast).
* MYSURU_HOSPITALS - the hospitals shown on the map (/mysuru). The site is
  restricted to Mysuru hospitals. Locations are approximate: each entry links
  to Google Maps for the exact address - confirm with the hospital directly.
  Blood-centre phone/email come from the public e-RaktKosh blood-centre
  directory (viewed 22 Nov 2026); entries without them show "not listed".
"""

# Common old / alternative spellings -> the official city name used here.
CITY_ALIASES = {
    "Bangalore": "Bengaluru",
    "Mysore": "Mysuru",
    "Mangalore": "Mangaluru",
    "Hubli": "Hubballi",
    "Belgaum": "Belagavi",
    "Gulbarga": "Kalaburagi",
    "Bellary": "Ballari",
    "Shimoga": "Shivamogga",
    "Tumkur": "Tumakuru",
    "Bijapur": "Vijayapura",
    "Hospet": "Hosapete",
    "Chikmagalur": "Chikkamagaluru",
    "Chickmagalur": "Chikkamagaluru",
    "Davangere": "Davanagere",
    "Chikballapur": "Chikkaballapur",
    "Bagalkote": "Bagalkot",
    "Mercara": "Madikeri",
    "Hubballi-Dharwad": "Hubballi",
}

# fmt: off
DISTRICTS = [
    {"name": "Bagalkot", "hq": "Bagalkot", "lat": 16.1691, "lng": 75.6615, "towns": ["Jamkhandi", "Ilkal", "Mudhol"]},
    {"name": "Ballari", "hq": "Ballari", "lat": 15.1394, "lng": 76.9214, "towns": ["Siruguppa", "Sandur"]},
    {"name": "Belagavi", "hq": "Belagavi", "lat": 15.8497, "lng": 74.4977, "towns": ["Gokak", "Chikkodi", "Athani"]},
    {"name": "Bengaluru Rural", "hq": "Doddaballapura", "lat": 13.2923, "lng": 77.5376, "towns": ["Devanahalli", "Hoskote", "Nelamangala"]},
    {"name": "Bengaluru Urban", "hq": "Bengaluru", "lat": 12.9716, "lng": 77.5946, "towns": ["Anekal", "Yelahanka"]},
    {"name": "Bidar", "hq": "Bidar", "lat": 17.9104, "lng": 77.5199, "towns": ["Basavakalyan", "Humnabad", "Bhalki"]},
    {"name": "Chamarajanagar", "hq": "Chamarajanagar", "lat": 11.9261, "lng": 76.9437, "towns": ["Kollegal", "Gundlupet"]},
    {"name": "Chikkaballapur", "hq": "Chikkaballapur", "lat": 13.4355, "lng": 77.7315, "towns": ["Chintamani", "Gauribidanur"]},
    {"name": "Chikkamagaluru", "hq": "Chikkamagaluru", "lat": 13.3153, "lng": 75.7754, "towns": ["Kadur", "Tarikere"]},
    {"name": "Chitradurga", "hq": "Chitradurga", "lat": 14.2251, "lng": 76.3980, "towns": ["Hiriyur", "Challakere"]},
    {"name": "Dakshina Kannada", "hq": "Mangaluru", "lat": 12.9141, "lng": 74.8560, "towns": ["Puttur", "Bantwal", "Ullal"]},
    {"name": "Davanagere", "hq": "Davanagere", "lat": 14.4644, "lng": 75.9218, "towns": ["Harihar", "Channagiri"]},
    {"name": "Dharwad", "hq": "Dharwad", "lat": 15.4589, "lng": 75.0078, "towns": ["Hubballi", "Kalghatgi"]},
    {"name": "Gadag", "hq": "Gadag", "lat": 15.4315, "lng": 75.6355, "towns": ["Ron", "Nargund"]},
    {"name": "Hassan", "hq": "Hassan", "lat": 13.0072, "lng": 76.0962, "towns": ["Arsikere", "Channarayapatna", "Sakleshpur"]},
    {"name": "Haveri", "hq": "Haveri", "lat": 14.7951, "lng": 75.3991, "towns": ["Ranebennur", "Byadgi"]},
    {"name": "Kalaburagi", "hq": "Kalaburagi", "lat": 17.3297, "lng": 76.8343, "towns": ["Sedam", "Jewargi", "Aland"]},
    {"name": "Kodagu", "hq": "Madikeri", "lat": 12.4244, "lng": 75.7382, "towns": ["Virajpet", "Kushalnagar", "Somwarpet"]},
    {"name": "Kolar", "hq": "Kolar", "lat": 13.1367, "lng": 78.1292, "towns": ["Kolar Gold Fields", "Malur", "Bangarapet"]},
    {"name": "Koppal", "hq": "Koppal", "lat": 15.3500, "lng": 76.1548, "towns": ["Gangavati", "Kushtagi"]},
    {"name": "Mandya", "hq": "Mandya", "lat": 12.5218, "lng": 76.8951, "towns": ["Maddur", "Malavalli", "Srirangapatna"]},
    {"name": "Mysuru", "hq": "Mysuru", "lat": 12.2958, "lng": 76.6394, "towns": ["Hunsur", "Nanjangud", "T. Narasipura", "K.R. Nagar", "Periyapatna", "H.D. Kote", "Saragur", "Saligrama"]},
    {"name": "Raichur", "hq": "Raichur", "lat": 16.2120, "lng": 77.3439, "towns": ["Sindhanur", "Manvi", "Lingasugur"]},
    {"name": "Ramanagara", "hq": "Ramanagara", "lat": 12.7209, "lng": 77.2799, "towns": ["Channapatna", "Kanakapura", "Magadi"]},
    {"name": "Shivamogga", "hq": "Shivamogga", "lat": 13.9299, "lng": 75.5681, "towns": ["Bhadravati", "Sagar", "Shikaripur"]},
    {"name": "Tumakuru", "hq": "Tumakuru", "lat": 13.3379, "lng": 77.1173, "towns": ["Tiptur", "Sira", "Kunigal"]},
    {"name": "Udupi", "hq": "Udupi", "lat": 13.3409, "lng": 74.7421, "towns": ["Manipal", "Kundapura", "Karkala"]},
    {"name": "Uttara Kannada", "hq": "Karwar", "lat": 14.8136, "lng": 74.1297, "towns": ["Sirsi", "Dandeli", "Bhatkal", "Kumta"]},
    {"name": "Vijayanagara", "hq": "Hosapete", "lat": 15.2689, "lng": 76.3909, "towns": ["Hagaribommanahalli", "Kudligi"]},
    {"name": "Vijayapura", "hq": "Vijayapura", "lat": 16.8302, "lng": 75.7100, "towns": ["Indi", "Muddebihal", "Sindagi"]},
    {"name": "Yadgir", "hq": "Yadgir", "lat": 16.7700, "lng": 77.1376, "towns": ["Shahapur", "Shorapur"]},
]
# fmt: on


# fmt: off
MYSURU_HOSPITALS = [
    {"name": "K.R. Hospital (Mysore Medical College)", "type": "Government", "area": "Irwin Road",
     "lat": 12.3145, "lng": 76.6485, "blood_centre": "K. R. Hospital Blood Centre",
     "phone": "9845817254", "email": "msr.krhospital.bb@gmail.com"},
    {"name": "Cheluvamba Hospital", "type": "Government", "area": "Irwin Road",
     "lat": 12.3158, "lng": 76.6466},
    {"name": "Sri Jayadeva Institute of Cardiovascular Sciences, Mysuru", "type": "Government", "area": "KRS Road",
     "lat": 12.3405, "lng": 76.6245, "blood_centre": "Jayadeva Blood Centre, Gokulam 3rd Stage",
     "phone": "8212336276", "email": "jayadevabbmysore@gmail.com"},
    {"name": "Rotary Mysore Chandrakala Hospital Blood Centre", "type": "Private",
     "area": "Kalidasa Road, Jayalakshmipuram", "lat": 12.3330, "lng": 76.6310,
     "blood_centre": "Rotary Mysore Chandrakala Hospital Blood Centre",
     "phone": "9731134312, 8214288638", "email": "rchbb.mysore@rediffmail.com"},
    {"name": "JSS Hospital", "type": "Private", "area": "Ramanuja Road, Agrahara",
     "lat": 12.2972, "lng": 76.6522},
    {"name": "Apollo BGS Hospitals", "type": "Private", "area": "Adichunchanagiri Road, Kuvempunagar",
     "lat": 12.2846, "lng": 76.6257},
    {"name": "Manipal Hospital, Mysuru", "type": "Private", "area": "Bannimantap, Ring Road",
     "lat": 12.3380, "lng": 76.6630},
    {"name": "Vikram Hospital", "type": "Private", "area": "Yadavagiri",
     "lat": 12.3240, "lng": 76.6320},
    {"name": "Narayana Multispeciality Hospital, Mysuru", "type": "Private", "area": "Hebbal",
     "lat": 12.3530, "lng": 76.6010},
    {"name": "Bharath Hospital & Institute of Oncology", "type": "Private", "area": "Hebbal, Outer Ring Road",
     "lat": 12.3470, "lng": 76.6160},
    {"name": "Gopala Gowda Shanthaveri Memorial Hospital", "type": "Private", "area": "T.K. Layout, Saraswathipuram",
     "lat": 12.3010, "lng": 76.6225},
]
# fmt: on


def mysuru_towns():
    """The service area: Mysuru city first, then the district's other towns (alphabetical)."""
    d = next(d for d in DISTRICTS if d["name"] == "Mysuru")
    return [d["hq"]] + sorted(d["towns"])


def canonical_city(city):
    """Map an alternative spelling (e.g. 'Bangalore') to the official name."""
    return CITY_ALIASES.get(city, city)


def district_for_city(city):
    """Return the district dict a city/town belongs to, or None."""
    city = canonical_city(city)
    for d in DISTRICTS:
        if city == d["hq"] or city == d["name"] or city in d["towns"]:
            return d
    return None


def city_names():
    """Every HQ and town, sorted - used for the city suggestions list."""
    names = set()
    for d in DISTRICTS:
        names.add(d["hq"])
        names.update(d["towns"])
    return sorted(names)


def hospital(name):
    """The MYSURU_HOSPITALS entry for a name, with contact fields always present."""
    for h in MYSURU_HOSPITALS:
        if h["name"] == name:
            return {"phone": None, "email": None, "blood_centre": None, **h}
    return None


def hospital_names():
    """Mysuru hospitals, sorted - used for the hospital suggestions list."""
    return sorted(h["name"] for h in MYSURU_HOSPITALS)


MYSURU_TOWNS = mysuru_towns()
