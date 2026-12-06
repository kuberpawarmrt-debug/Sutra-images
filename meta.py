# Collects full licence details for every picture the site uses: title, author,
# licence name and link, and source page. Reads meta_in.json, writes credits.json.
# Items with "prefix" have a cut-off title and are completed by prefix search;
# items with "search" have no known file yet: we take the lead image of the
# matching Wikipedia article (Commons files only) and download it to img_m/.
import html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

UA = "SutraCredits/1.0 (https://github.com/kuberpawarmrt-debug/Sutra-images; Indian Chronicle history site)"


def get(url, tries=8):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                time.sleep(1)  # stay well under Wikimedia's rate limits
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
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    w = s.split(" ")  # "Unknown author Unknown author" -> "Unknown author"
    h = len(w) // 2
    if len(w) % 2 == 0 and w[:h] == w[h:]:
        s = " ".join(w[:h])
    return s[:200]


items = json.load(open("meta_in.json"))
os.makedirs("img_m", exist_ok=True)

for it in items:
    try:
        if it.get("prefix"):
            r = api("commons.wikimedia.org", action="query", list="allimages", aiprefix=it["title"], ailimit=1)
            hits = r.get("query", {}).get("allimages", [])
            if hits:
                it["title"] = hits[0]["name"].replace("_", " ")
            else:
                print("no match for prefix", it["key"], it["title"], file=sys.stderr)
        if "search" in it:
            r = api("en.wikipedia.org", action="query", generator="search", gsrsearch=it["search"],
                    gsrlimit=1, prop="pageimages", piprop="name")
            pages = r.get("query", {}).get("pages", [])
            if pages and pages[0].get("pageimage"):
                it["title"] = pages[0]["pageimage"].replace("_", " ")
                it["article"] = pages[0]["title"]
    except Exception as e:
        print("error", it["key"], e, file=sys.stderr)

out = {}
todo = [it for it in items if it.get("title")]
for n in range(0, len(todo), 50):
    batch = todo[n:n + 50]
    try:
        r = api("commons.wikimedia.org", action="query", titles="|".join("File:" + it["title"] for it in batch),
                prop="imageinfo", iiprop="url|extmetadata", iiurlwidth=500,
                iiextmetadatafilter="Artist|LicenseShortName|LicenseUrl|Credit|ObjectName|AttributionRequired")
    except Exception as e:
        print("error batch", n, e, file=sys.stderr)
        continue
    q = r.get("query", {})
    norm = {x["from"]: x["to"] for x in q.get("normalized", [])}
    pages = {p["title"]: p for p in q.get("pages", [])}
    for it in batch:
        t = "File:" + it["title"]
        p = pages.get(norm.get(t, t))
        if not p or p.get("missing") or "imageinfo" not in p:
            print("not on Commons", it["key"], it["title"], file=sys.stderr)
            continue
        ii = p["imageinfo"][0]
        md = ii.get("extmetadata", {})
        v = lambda k: clean(md.get(k, {}).get("value"))
        rec = {"title": p["title"][5:], "artist": v("Artist") or v("Credit") or "Unknown author",
               "licence": v("LicenseShortName"), "licenceUrl": md.get("LicenseUrl", {}).get("value", ""),
               "url": ii.get("descriptionurl", "")}
        if "search" in it:
            thumb = ii.get("thumburl") or ii["url"]
            ext = ".png" if thumb.lower().endswith(".png") else ".jpg"
            path = f"img_m/{it['key'][2:]}{ext}"
            open(path, "wb").write(get(thumb))
            rec.update(file=path, article=it.get("article", ""))
        out[it["key"]] = rec

json.dump(out, open("credits.json", "w"), ensure_ascii=False, indent=0)
print("credits for", len(out), "of", len(items), "pictures")
