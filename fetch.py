# Fetches one freely licensed Wikimedia Commons picture per Sūtra entry.
# For each line of list.tsv (id, kind, name) it finds the best-matching English
# Wikipedia article, takes that article's lead image, and keeps it only if the file
# lives on Commons (so no "fair use" pictures). People get 500px, header pictures 1280px. Saves img/<id>.jpg|png and manifest.json.
import json, os, re, sys, time, urllib.error, urllib.parse, urllib.request, html

UA = "SutraImageFetcher/1.1 (https://github.com/kuberpawarmrt-debug/Sutra-images; Indian Chronicle history site)"
os.makedirs("img", exist_ok=True)
man = json.load(open("manifest.json")) if os.path.exists("manifest.json") else {}


def get(url, tries=8):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                time.sleep(1)  # Wikimedia rate-limits bursts (HTTP 429); stay well under it
                return r.read()
        except urllib.error.HTTPError as e:
            if i == tries - 1 or e.code not in (429, 500, 502, 503, 504):
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 15 * (i + 1))
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))


def api(host, **p):
    p.update(format="json", formatversion="2")
    return json.loads(get(f"https://{host}/w/api.php?" + urllib.parse.urlencode(p)))


def clean(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def lead_image(name):
    r = api("en.wikipedia.org", action="query", generator="search", gsrsearch=name,
            gsrlimit=1, prop="pageimages", piprop="name")
    pages = r.get("query", {}).get("pages", [])
    if not pages:
        return None, None
    p = pages[0]
    return p.get("title"), p.get("pageimage")


PEOPLE = {"person", "ruler", "athlete"}


def commons_info(fname, width):
    r = api("commons.wikimedia.org", action="query", titles="File:" + fname, prop="imageinfo",
            iiprop="url|extmetadata|mime", iiurlwidth=width)
    p = r["query"]["pages"][0]
    if p.get("missing") or "imageinfo" not in p:
        return None  # not on Commons: a local, usually non-free, file
    return p["imageinfo"][0]


import concurrent.futures as cf
BUDGET = time.time() + 50 * 60

lines = [l.rstrip("\n").split("\t") for l in open("list.tsv", encoding="utf8") if l.strip()]
def one(row):
    id_, kind, name = row
    title, img = lead_image(name)
    rec = {"name": name, "kind": kind, "article": title}
    info = commons_info(img, 500 if kind in PEOPLE else 1280) if img else None
    if not info:
        rec["skip"] = "no free lead image" if img else "no image"
        return id_, rec
    md = info.get("extmetadata", {})
    lic = clean(md.get("LicenseShortName", {}).get("value"))
    if re.search(r"fair use|non-free", lic, re.I):
        rec["skip"] = "non-free: " + lic
        return id_, rec
    thumb = info.get("thumburl") or info["url"]
    ext = ".png" if thumb.lower().endswith((".png", ".svg.png")) else ".jpg"
    path = f"img/{id_}{ext}"
    open(path, "wb").write(get(thumb))
    rec.update(file=path, commons=info.get("descriptionurl"), licence=lic,
               artist=clean(md.get("Artist", {}).get("value"))[:160],
               credit=clean(md.get("Credit", {}).get("value"))[:160])
    return id_, rec


todo = [r for r in lines if r[0] not in man][:200]  # one batch of 200 entries per run
with cf.ThreadPoolExecutor(1) as ex:
    for n, fut in enumerate(cf.as_completed([ex.submit(one, r) for r in todo]), 1):
        try:
            id_, rec = fut.result()
            man[id_] = rec
        except Exception as e:
            print("error", e, file=sys.stderr)
        if n % 25 == 0:
            json.dump(man, open("manifest.json", "w"), ensure_ascii=False, indent=0)
            print(len(man), "of", len(lines), "checked", flush=True)
        if time.time() > BUDGET:
            ex.shutdown(cancel_futures=True)
            break

json.dump(man, open("manifest.json", "w"), ensure_ascii=False, indent=0)
open("remaining", "w").write(str(len(lines) - len(man)))
print("finished:", sum(1 for r in man.values() if "file" in r), "pictures of", len(lines))
