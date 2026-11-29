#!/usr/bin/env python3
"""EOTG collector — pulls live streams from Twitch + YouTube, places them by
title, and writes pins.json. Stdlib only. Runs in GitHub Actions on a schedule.

Env: TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET, YOUTUBE_API_KEY (any may be
missing; that source is skipped). YouTube is quota-expensive, so it is only
queried when yt_state.json says the last YouTube pull is > YT_INTERVAL old.
If a source fails mid-run, its previous pins are kept (stale beats empty).
"""
import json, os, re, sys, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
PINS_PATH = os.path.join(HERE, "pins.json")
YT_STATE_PATH = os.path.join(HERE, "yt_state.json")
YT_INTERVAL = 3 * 3600  # seconds between YouTube pulls
MAX_PINS = 500
TWITCH_GAMES = ["IRL", "Travel & Outdoors"]
TWITCH_PAGES_PER_GAME = 5
YT_QUERIES = ["live walking tour", "live walk city", "live cam", "earthcam live",
              "live street walk", "city live stream", "live harbor cam", "live beach cam"]

# ---------------------------------------------------------------- gazetteer
def load_gazetteer():
    cities = {}
    path = os.path.join(HERE, "gazetteer.tsv")
    with open(path, encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 6:
                continue
            cities[p[0]] = (p[1], p[2], int(p[3]), float(p[4]), float(p[5]), int(p[6]) if len(p) > 6 else 1)
    return cities

STOP = {'nice','reading','mobile','bath','wells','split','hope','live','york','turkey','china','jordan','georgia','peru','lima','oslo',
        'of','best','pop','most','golden','apex','holiday','surprise','asia','man','tours','paradise','brookhaven','solo','free','york city',
        'date','una','koro','lunch','day','night','city','town','port','fort','san','santa','mount','lake','falls','beach','park',
        'the','a','an','in','on','at','to','with','for','from','med','los','las','tour','der','die','das','und','von','den','het','een',
        'les','des','del','con','por','para','på','och','att','det','som','han','hun','til','fra','ved','om','av','i','og','en','et',
        'international','can','will','just','like','new','top','big','one','two','day','live stream'}
COUNTRY_CC = {'colombia':'CO','mexico':'MX','panama':'PA','cuba':'CU','chile':'CL','india':'IN','japan':'JP','canada':'CA','france':'FR',
 'australia':'AU','italy':'IT','spain':'ES','portugal':'PT','greece':'GR','egypt':'EG','morocco':'MA','nigeria':'NG','kenya':'KE',
 'ghana':'GH','iran':'IR','iraq':'IQ','israel':'IL','oman':'OM','yemen':'YE','sudan':'SD','chad':'TD','mali':'ML','niger':'NE',
 'congo':'CG','guinea':'GN','liberia':'LR','togo':'TG','benin':'BJ','burundi':'BI','rwanda':'RW','malawi':'MW','botswana':'BW',
 'namibia':'NA','gabon':'GA','russia':'RU','ukraine':'UA','thailand':'TH','vietnam':'VN','cambodia':'KH','nepal':'NP','mongolia':'MN',
 'armenia':'AM','azerbaijan':'AZ','kazakhstan':'KZ','uzbekistan':'UZ','afghanistan':'AF','pakistan':'PK','bangladesh':'BD','myanmar':'MM',
 'philippines':'PH','indonesia':'ID','malaysia':'MY','argentina':'AR','brazil':'BR','venezuela':'VE','guyana':'GY','belize':'BZ',
 'guatemala':'GT','honduras':'HN','nicaragua':'NI','paraguay':'PY','uruguay':'UY','bolivia':'BO','ecuador':'EC','germany':'DE',
 'poland':'PL','romania':'RO','bulgaria':'BG','serbia':'RS','croatia':'HR','hungary':'HU','austria':'AT','belgium':'BE',
 'netherlands':'NL','denmark':'DK','norway':'NO','sweden':'SE','finland':'FI','ireland':'IE','iceland':'IS','estonia':'EE',
 'latvia':'LV','lithuania':'LT','slovakia':'SK','slovenia':'SI','albania':'AL','moldova':'MD','belarus':'BY','cyprus':'CY','malta':'MT'}
COUNTRIES = {'united states','usa','america','india','pakistan','bangladesh','indonesia','philippines','vietnam','thailand','japan','korea','south korea','china','taiwan','australia','canada','mexico','brazil','argentina','colombia','peru','chile','venezuela','nigeria','kenya','ghana','ethiopia','egypt','morocco','algeria','south africa','ukraine','russia','turkey','iran','iraq','saudi arabia','israel','palestine','france','germany','italy','spain','portugal','netherlands','belgium','poland','romania','greece','sweden','norway','finland','denmark','ireland','england','scotland','wales','united kingdom','britain','new zealand','sri lanka','nepal','myanmar','cambodia','malaysia','singapore','afghanistan','uzbekistan','kazakhstan'}
US_STATES = {'alabama','alaska','arizona','arkansas','california','colorado','connecticut','delaware','florida','georgia','hawaii','idaho','illinois','indiana','iowa','kansas','kentucky','louisiana','maine','maryland','massachusetts','michigan','minnesota','mississippi','missouri','montana','nebraska','nevada','new hampshire','new jersey','new mexico','new york','north carolina','north dakota','ohio','oklahoma','oregon','pennsylvania','rhode island','south carolina','south dakota','tennessee','texas','utah','vermont','virginia','washington','west virginia','wisconsin','wyoming'}
LANDMARKS = {'times square','eiffel tower','statue of liberty','golden gate','hollywood','las vegas strip','walt disney world','magic kingdom','disneyland','central park','big ben','london eye','colosseum','santorini','mt fuji','mount fuji','shibuya','venice beach','santa monica','bourbon street','french quarter','niagara falls','grand canyon','yellowstone','yosemite','heathrow','gatwick','route 66','great wall','sydney opera house','taj mahal','burj khalifa','red square','buckingham palace'}
LANDMARK_COORDS = {  # landmark -> (place label, lat, lon)
 'times square': ('Times Square, New York', 40.758, -73.9855), 'eiffel tower': ('Eiffel Tower, Paris', 48.8584, 2.2945),
 'statue of liberty': ('Statue of Liberty, New York', 40.6892, -74.0445), 'golden gate': ('Golden Gate, San Francisco', 37.8199, -122.4783),
 'hollywood': ('Hollywood, Los Angeles', 34.0928, -118.3287), 'las vegas strip': ('Las Vegas Strip', 36.1147, -115.1728),
 'walt disney world': ('Walt Disney World, Florida', 28.3852, -81.5639), 'magic kingdom': ('Magic Kingdom, Florida', 28.4177, -81.5812),
 'disneyland': ('Disneyland, California', 33.8121, -117.9190), 'central park': ('Central Park, New York', 40.7829, -73.9654),
 'big ben': ('Big Ben, London', 51.5007, -0.1246), 'london eye': ('London Eye', 51.5033, -0.1196),
 'colosseum': ('Colosseum, Rome', 41.8902, 12.4922), 'santorini': ('Santorini, Greece', 36.4618, 25.3760),
 'mt fuji': ('Mount Fuji, Japan', 35.3606, 138.7274), 'mount fuji': ('Mount Fuji, Japan', 35.3606, 138.7274),
 'shibuya': ('Shibuya, Tokyo', 35.6595, 139.7005), 'venice beach': ('Venice Beach, California', 33.9850, -118.4695),
 'santa monica': ('Santa Monica, California', 34.0195, -118.4912), 'bourbon street': ('Bourbon Street, New Orleans', 29.9590, -90.0650),
 'french quarter': ('French Quarter, New Orleans', 29.9584, -90.0644), 'niagara falls': ('Niagara Falls', 43.0962, -79.0377),
 'grand canyon': ('Grand Canyon, Arizona', 36.1069, -112.1129), 'yellowstone': ('Yellowstone', 44.4280, -110.5885),
 'yosemite': ('Yosemite, California', 37.7459, -119.5932), 'heathrow': ('Heathrow, London', 51.4700, -0.4543),
 'gatwick': ('Gatwick, London', 51.1537, -0.1821), 'route 66': ('Route 66, USA', 35.2220, -101.8313),
 'great wall': ('Great Wall, China', 40.4319, 116.5704), 'sydney opera house': ('Sydney Opera House', -33.8568, 151.2153),
 'taj mahal': ('Taj Mahal, India', 27.1751, 78.0421), 'burj khalifa': ('Burj Khalifa, Dubai', 25.1972, 55.2744),
 'red square': ('Red Square, Moscow', 55.7539, 37.6208), 'buckingham palace': ('Buckingham Palace, London', 51.5014, -0.1419)}
ALIASES = {'nyc': 'new york city', 'n.y.c.': 'new york city', 'saigon': 'ho chi minh city',
           'bombay': 'mumbai', 'peking': 'beijing', 'washington dc': 'washington',
           'st petersburg': 'saint petersburg', 'st. petersburg': 'saint petersburg', 'spb': 'saint petersburg'}
# country code -> (country name, capital lat, capital lon) for flag-emoji pins
CAPITALS = {'US':('United States',38.8951,-77.0363),'GB':('United Kingdom',51.5074,-0.1278),'FR':('France',48.8566,2.3522),
 'DE':('Germany',52.5200,13.4050),'ES':('Spain',40.4168,-3.7038),'IT':('Italy',41.9028,12.4964),'PT':('Portugal',38.7223,-9.1393),
 'NL':('Netherlands',52.3676,4.9041),'BE':('Belgium',50.8503,4.3517),'AR':('Argentina',-34.6037,-58.3816),'BR':('Brazil',-15.7939,-47.8828),
 'MX':('Mexico',19.4326,-99.1332),'JP':('Japan',35.6762,139.6503),'KR':('South Korea',37.5665,126.9780),'CN':('China',39.9042,116.4074),
 'IN':('India',28.6139,77.2090),'AU':('Australia',-35.2809,149.1300),'CA':('Canada',45.4215,-75.6972),'RU':('Russia',55.7558,37.6173),
 'UA':('Ukraine',50.4501,30.5234),'PL':('Poland',52.2297,21.0122),'TR':('Turkey',39.9334,32.8597),'EG':('Egypt',30.0444,31.2357),
 'ZA':('South Africa',-25.7479,28.2293),'SE':('Sweden',59.3293,18.0686),'NO':('Norway',59.9139,10.7522),'DK':('Denmark',55.6761,12.5683),
 'FI':('Finland',60.1699,24.9384),'IE':('Ireland',53.3498,-6.2603),'GR':('Greece',37.9838,23.7275),'CZ':('Czechia',50.0755,14.4378),
 'AT':('Austria',48.2082,16.3738),'CH':('Switzerland',46.9480,7.4474),'HU':('Hungary',47.4979,19.0402),'RO':('Romania',44.4268,26.1025),
 'TH':('Thailand',13.7563,100.5018),'VN':('Vietnam',21.0278,105.8342),'ID':('Indonesia',-6.2088,106.8456),'PH':('Philippines',14.5995,120.9842),
 'MY':('Malaysia',3.1390,101.6869),'SG':('Singapore',1.3521,103.8198),'NZ':('New Zealand',-41.2865,174.7762),'CL':('Chile',-33.4489,-70.6693),
 'CO':('Colombia',4.7110,-74.0721),'PE':('Peru',-12.0464,-77.0428),'NG':('Nigeria',9.0765,7.3986),'KE':('Kenya',-1.2921,36.8219),
 'MA':('Morocco',33.9716,-6.8498),'IL':('Israel',31.7683,35.2137),'SA':('Saudi Arabia',24.7136,46.6753),'AE':('UAE',24.4539,54.3773),
 'PK':('Pakistan',33.7294,73.0931),'BD':('Bangladesh',23.8103,90.4125),'LK':('Sri Lanka',6.9271,79.8612),'NP':('Nepal',27.7172,85.3240),
 'MM':('Myanmar',19.7633,96.0785),'KH':('Cambodia',11.5449,104.8922),'KZ':('Kazakhstan',51.1694,71.4491),'UZ':('Uzbekistan',41.2995,69.2401),
 'AF':('Afghanistan',34.5553,69.2075),'IQ':('Iraq',33.3152,44.3661),'IR':('Iran',35.6892,51.3890),'TW':('Taiwan',25.0330,121.5654)}
NAME_CC = dict(COUNTRY_CC)
NAME_CC.update({'united states': 'US', 'usa': 'US', 'america': 'US', 'england': 'GB', 'scotland': 'GB', 'wales': 'GB',
 'britain': 'GB', 'united kingdom': 'GB', 'south korea': 'KR', 'korea': 'KR', 'sri lanka': 'LK', 'new zealand': 'NZ',
 'south africa': 'ZA', 'saudi arabia': 'SA', 'turkey': 'TR', 'taiwan': 'TW'})
STATE_CAPS = {'new york':('New York (state)',40.7128,-74.0060),'california':('California',34.0522,-118.2437),'texas':('Texas',29.7604,-95.3698),
 'florida':('Florida',30.4383,-84.2807),'washington':('Washington (state)',47.0379,-122.9007),'georgia':('Georgia (state)',33.7490,-84.3880),
 'colorado':('Colorado',39.7392,-104.9903),'arizona':('Arizona',33.4484,-112.0740),'illinois':('Illinois',41.8781,-87.6298),
 'nevada':('Nevada',36.1699,-115.1398),'oregon':('Oregon',45.5152,-122.6784),'hawaii':('Hawaii',21.3099,-157.8581)}

def flag_country(title):
    m = re.search(r'[\U0001F1E6-\U0001F1FF]{2}', title)
    if not m:
        return None
    pair = m.group(0)
    code = ''.join(chr(ord(c) - 0x1F1E6 + 65) for c in pair)
    return CAPITALS.get(code)

def find_phrases(text_low, phrases):
    return [ph for ph in phrases if re.search(r'(?<![a-z])' + re.escape(ph) + r'(?![a-z])', text_low)]

def classify(title, cities):
    """Return (level, place, lat, lon) or ('none', None, None, None)."""
    low = ' ' + title.lower() + ' '
    fc = flag_country(title)
    lm = find_phrases(low, LANDMARKS)
    if lm and lm[0] in LANDMARK_COORDS:
        label, lat, lon = LANDMARK_COORDS[lm[0]]
        return 'high', label, lat, lon
    words = re.findall(r"[a-zà-ÿ'’.-]+", title.lower())
    ngrams = set()
    for n in (1, 2, 3):
        for i in range(len(words) - n + 1):
            ngrams.add(' '.join(words[i:i + n]).strip(".'’-"))
    hits = {}
    for ng in ngrams:
        if ng in STOP:
            continue
        if ng in ALIASES and ALIASES[ng] in cities:
            hits[ng] = [cities[ALIASES[ng]]]
        elif ng in cities:
            hits.setdefault(ng, []).append(cities[ng])
    countries = find_phrases(low, COUNTRIES)
    states = find_phrases(low, US_STATES)
    # demote city hits whose name is exactly a country name from a DIFFERENT
    # country (e.g. "Colombia" the Cuban town vs Colombia the country)
    demoted_country = None
    for ng in list(hits):
        if ng in COUNTRY_CC:
            top = max(hits[ng], key=lambda x: x[2])
            if top[1] != COUNTRY_CC[ng]:
                demoted_country = ng
                del hits[ng]
    if hits:
        # prefer hits on a city's primary name over alternate-name hits
        def best_of(pool):
            best = None
            for ng, lst in pool.items():
                top = max(lst, key=lambda x: x[2])
                if best is None or top[2] > best[1][2]:
                    best = (ng, top)
            return best
        primary = {ng: lst for ng, lst in hits.items() if max(lst, key=lambda x: x[2])[5] == 1}
        _, top = best_of(primary) if primary else best_of(hits)
        name, cc, pop, lat, lon = top[:5]
        distinct_countries = len({x[1] for lst in hits.values() for x in lst})
        if pop >= 500000 and distinct_countries <= 2:
            return 'high', f"{name}, {cc}", lat, lon
        if countries or states:
            return 'high', f"{name}, {cc}", lat, lon
        return 'medium', f"{name}, {cc}", lat, lon
    if demoted_country:
        cc = COUNTRY_CC[demoted_country]
        if cc in CAPITALS:
            cname, clat, clon = CAPITALS[cc]
            return 'country', cname, clat, clon
        return 'country', demoted_country.title(), None, None
    if fc:
        name, lat, lon = fc
        return 'medium', name, lat, lon
    if countries:
        cname = countries[0]
        cc = NAME_CC.get(cname)
        if cc and cc in CAPITALS:
            label, clat, clon = CAPITALS[cc]
            return 'country', label, clat, clon
        return 'country', cname.title(), None, None
    if states:
        st = states[0]
        if st in STATE_CAPS:
            label, lat, lon = STATE_CAPS[st]
            return 'country', label, lat, lon
        return 'country', st.title(), None, None
    return 'none', None, None, None

# ---------------------------------------------------------------- http
def http_json(url, headers=None, data=None, method=None):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8'))

# ---------------------------------------------------------------- sources
def fetch_twitch(cid, secret):
    tok = http_json('https://id.twitch.tv/oauth2/token?' + urllib.parse.urlencode(
        {'client_id': cid, 'client_secret': secret, 'grant_type': 'client_credentials'}),
        data=b'', method='POST')['access_token']
    H = {'Client-Id': cid, 'Authorization': 'Bearer ' + tok}
    streams = []
    for game_name in TWITCH_GAMES:
        g = http_json('https://api.twitch.tv/helix/games?' + urllib.parse.urlencode({'name': game_name}), headers=H)
        if not g.get('data'):
            continue
        gid = g['data'][0]['id']
        cursor = None
        for _ in range(TWITCH_PAGES_PER_GAME):
            q = {'game_id': gid, 'first': 100}
            if cursor:
                q['after'] = cursor
            page = http_json('https://api.twitch.tv/helix/streams?' + urllib.parse.urlencode(q), headers=H)
            for s in page.get('data', []):
                streams.append({'platform': 'Twitch', 'channel': s['user_login'],
                                'title': s['title'], 'viewers': s.get('viewer_count', 0)})
            cursor = (page.get('pagination') or {}).get('cursor')
            if not cursor:
                break
    return streams

def fetch_youtube(key):
    out, seen = [], set()
    for q in YT_QUERIES:
        url = 'https://www.googleapis.com/youtube/v3/search?' + urllib.parse.urlencode(
            {'part': 'snippet', 'type': 'video', 'eventType': 'live', 'maxResults': 50, 'q': q, 'key': key})
        try:
            data = http_json(url)
        except urllib.error.HTTPError as e:
            print(f"YouTube query failed ({q}): HTTP {e.code}", file=sys.stderr)
            continue
        for it in data.get('items', []):
            vid = (it.get('id') or {}).get('videoId')
            if not vid or vid in seen:
                continue
            seen.add(vid)
            out.append({'platform': 'YouTube', 'videoId': vid,
                        'title': (it.get('snippet') or {}).get('title', ''), 'viewers': None})
    return out

# ---------------------------------------------------------------- main
def to_pin(s, cities):
    level, place, lat, lon = classify(s['title'], cities)
    if level in ('none',):
        return None
    if level == 'country':
        # Text-named country/state only: trustworthy for Twitch IRL (streamers
        # title where they ARE), misleading for YouTube (news topics). Flag
        # pins (handled above as medium) are fine for both.
        if s['platform'] != 'Twitch' or lat is None:
            return None
        level = 'medium'
    pin = {'lat': lat, 'lon': lon, 'place': place, 'level': level,
           'platform': s['platform'], 'title': s['title'], 'viewers': s.get('viewers')}
    if s['platform'] == 'Twitch':
        pin['channel'] = s['channel']
    else:
        pin['videoId'] = s['videoId']
    return pin

def main():
    if '--selftest' in sys.argv:
        cities = load_gazetteer()
        import collections
        for path in sys.argv[sys.argv.index('--selftest') + 1:]:
            rows = json.load(open(path))
            cnt = collections.Counter()
            for r in rows:
                cnt[classify(r['title'], cities)[0]] += 1
            print(path, dict(cnt), 'total', len(rows))
        return
    cities = load_gazetteer()
    old_pins = []
    if os.path.exists(PINS_PATH):
        try:
            old_pins = json.load(open(PINS_PATH)).get('pins', [])
        except Exception:
            old_pins = []
    new_pins, failed_sources = [], set()
    # Twitch
    cid, secret = os.environ.get('TWITCH_CLIENT_ID'), os.environ.get('TWITCH_CLIENT_SECRET')
    if cid and secret:
        try:
            raw = fetch_twitch(cid, secret)
            new_pins += [p for p in (to_pin(s, cities) for s in raw) if p]
            print(f"Twitch: {len(raw)} streams -> {len(new_pins)} pins")
        except Exception as e:
            print(f"Twitch failed: {e}", file=sys.stderr)
            failed_sources.add('Twitch')
    else:
        print("Twitch: credentials not set, skipped")
        failed_sources.add('Twitch')
    # YouTube (throttled)
    ykey = os.environ.get('YOUTUBE_API_KEY')
    last_yt = 0
    if os.path.exists(YT_STATE_PATH):
        try:
            last_yt = json.load(open(YT_STATE_PATH)).get('last_yt', 0)
        except Exception:
            last_yt = 0
    yt_due = (time.time() - last_yt) > YT_INTERVAL
    if ykey and yt_due:
        try:
            raw = fetch_youtube(ykey)
            yt_pins = [p for p in (to_pin(s, cities) for s in raw) if p]
            new_pins += yt_pins
            json.dump({'last_yt': time.time()}, open(YT_STATE_PATH, 'w'))
            print(f"YouTube: {len(raw)} streams -> {len(yt_pins)} pins")
        except Exception as e:
            print(f"YouTube failed: {e}", file=sys.stderr)
            failed_sources.add('YouTube')
    elif ykey:
        print("YouTube: not due yet, keeping previous pins")
        failed_sources.add('YouTube')  # keep old ones below
    else:
        print("YouTube: API key not set, skipped")
        failed_sources.add('YouTube')
    # keep previous pins for failed/skipped sources
    for p in old_pins:
        if p.get('platform') in failed_sources:
            new_pins.append(p)
    # dedupe + sort + cap
    seen, pins = set(), []
    for p in sorted(new_pins, key=lambda x: -(x.get('viewers') or 0)):
        key = (p['platform'], p.get('channel') or p.get('videoId'))
        if key in seen:
            continue
        seen.add(key)
        pins.append(p)
    pins = pins[:MAX_PINS]
    out = {'generated_at': datetime.now(timezone.utc).isoformat(), 'count': len(pins), 'pins': pins}
    json.dump(out, open(PINS_PATH, 'w'), indent=1)
    print(f"pins.json written: {len(pins)} pins")

if __name__ == '__main__':
    main()
