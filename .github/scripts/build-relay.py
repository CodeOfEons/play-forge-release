"""Builds the PlayForge relay snapshot: giveaways, worth, deals and giveaway images."""
import json, os, re, shutil, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

OUT, PREV = sys.argv[1], sys.argv[2]
UA = 'PlayForge-relay/1.0 (+https://github.com/CodeOfEons/play-forge-release)'
GP = 'https://www.gamerpower.com/api'
CS = 'https://www.cheapshark.com/api/1.0'
IMG = re.compile(r'^https://www\.gamerpower\.com/offers/([0-9a-z]+)/([0-9A-Za-z_-]+\.(?:jpg|jpeg|png|webp))$')
NOW = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def fetch(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception as e:
            last = e
            time.sleep(3 * (i + 1))
    raise last


def get_json(url):
    return json.loads(fetch(url))


def prev_json(name):
    try:
        with open(os.path.join(PREV, name)) as f:
            return json.load(f)
    except Exception:
        return {}


def write(name, data):
    with open(os.path.join(OUT, name), 'w') as f:
        json.dump(data, f, separators=(',', ':'))


os.makedirs(OUT, exist_ok=True)

# Giveaways
old = prev_json('giveaways.json')
feed = {'source': 'https://www.gamerpower.com'}
try:
    items = get_json(f'{GP}/giveaways')
    if not isinstance(items, list) or not items:
        raise ValueError('empty giveaways')
    feed.update(updatedAt=NOW, giveaways=items)
except Exception as e:
    print('giveaways failed, keeping previous:', e)
    if not old.get('giveaways'):
        raise
    feed.update(updatedAt=old.get('updatedAt'), giveaways=old['giveaways'])
try:
    feed['worth'] = get_json(f'{GP}/worth')
except Exception as e:
    print('worth failed:', e)
    if old.get('worth'):
        feed['worth'] = old['worth']

# Images
paths = set()
for item in feed['giveaways']:
    for key in ('thumbnail', 'image'):
        m = IMG.match(item.get(key) or '')
        if m:
            paths.add(f'{m.group(1)}/{m.group(2)}')


def mirror(path):
    dst = os.path.join(OUT, 'images', path)
    src = os.path.join(PREV, 'images', path)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        if os.path.exists(src):
            shutil.copyfile(src, dst)
        else:
            data = fetch(f'https://www.gamerpower.com/offers/{path}', tries=2)
            if len(data) < 100:
                return None
            with open(dst, 'wb') as f:
                f.write(data)
        return path
    except Exception as e:
        print('image failed', path, e)
        return None


with ThreadPoolExecutor(4) as pool:
    feed['images'] = sorted(p for p in pool.map(mirror, sorted(paths)) if p)

# Keep images of recently ended giveaways so saved items still show them.
retired = old.get('retired', {})
now_s = int(time.time())
for path in old.get('images', []):
    if path not in paths:
        retired.setdefault(path, now_s)
kept = {}
for path, since in retired.items():
    src = os.path.join(PREV, 'images', path)
    if path in paths or now_s - since > 30 * 86400 or not os.path.exists(src):
        continue
    dst = os.path.join(OUT, 'images', path)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)
    kept[path] = since
feed['retired'] = kept
write('giveaways.json', feed)

# Deals
old_deals = prev_json('deals.json')
deals = {'source': 'https://www.cheapshark.com'}
try:
    default = get_json(f'{CS}/deals?upperPrice=100&pageSize=50&sortBy=DealRating')
    time.sleep(1)
    best = get_json(f'{CS}/deals?sortBy=DealRating&onSale=1&pageSize=5')
    if not isinstance(default, list) or not default or not isinstance(best, list):
        raise ValueError('empty deals')
    deals.update(updatedAt=NOW, deals=default, best=best)
except Exception as e:
    print('deals failed, keeping previous:', e)
    deals = old_deals
try:
    time.sleep(1)
    deals['stores'] = get_json(f'{CS}/stores')
except Exception as e:
    print('stores failed:', e)
    if old_deals.get('stores'):
        deals['stores'] = old_deals['stores']
if deals.get('deals'):
    write('deals.json', deals)

with open(os.path.join(OUT, 'README.md'), 'w') as f:
    f.write('# PlayForge data relay\n\nGiveaway data and images provided by [GamerPower](https://www.gamerpower.com).\n'
            'Deal data provided by [CheapShark](https://www.cheapshark.com).\n')
print(len(feed['giveaways']), 'giveaways,', len(feed['images']), 'images,', len(deals.get('deals', [])), 'deals')
