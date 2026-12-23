#!/usr/bin/env python3
"""Makes switch-icons.json: the icon every game has on the console, as links to Nintendo's own server. No pictures are stored.
Source: https://github.com/blawar/titledb (MIT). Run by .github/workflows/icons.yml once a month."""
import base64, json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from discord import plain
START, END = "https://img-eshop.cdn.nintendo.net/i/", ".jpg"
icons, names, by_id = [], {}, {}
for region in ("US.en", "GB.en", "DE.de", "FR.fr", "ES.es", "IT.it", "NL.nl", "PT.pt", "JP.ja"):
    with urllib.request.urlopen(f"https://raw.githubusercontent.com/blawar/titledb/master/{region}.json", timeout=120) as f: games = json.load(f)
    # real games before demos, so that a demo never takes a name
    for g in sorted(games.values(), key=lambda g: (bool(g.get("isDemo")), str(g.get("id")))):
        i, name, url = str(g.get("id") or ""), plain(g.get("name") or ""), g.get("iconUrl") or ""
        if not (i.endswith("000") and name and url.startswith(START) and url.endswith(END)): continue
        if i not in by_id: by_id[i] = len(icons); icons.append(base64.b64encode(bytes.fromhex(url[len(START):-len(END)])).decode().rstrip("="))
        names.setdefault(name, by_id[i])
    print(region, len(names), "names", len(icons), "icons", flush=True)
if len(icons) < 15000: sys.exit("too few, something is wrong")
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "switch-icons.json"), "w", encoding="utf-8") as f: json.dump({"icons": icons, "names": names}, f, separators=(",", ":"), ensure_ascii=False)
