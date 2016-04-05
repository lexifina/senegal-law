"""Records in constitution/notes.json the status of Title XIII (Dispositions transitoires, articles 104-108),
as the Conseil constitutionnel's consolidated text states it, and checks the note against that page.

    python -X utf8 tools/constitution/status.py --repo DIR [--src FILE]

Standard library only. Other keys of notes.json are kept.
"""
import argparse
import html
import json
import os
import re
import urllib.request

URL = "https://conseilconstitutionnel.sn/la-constitution/"
NOTE = ("Article 5 de la loi constitutionnelle n° 2016-10 du 5 avril 2016 portant révision de la Constitution (JORS, "
        "numéro spécial 6926 du 07 avril 2016, p. 505), article abrogeant les articles 104 à 108 de la Constitution.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--src")
    a = ap.parse_args()
    raw = (open(a.src, "rb").read() if a.src else urllib.request.urlopen(
        urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read()).decode("utf-8")
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))
    if NOTE not in text:
        raise SystemExit("note not found on the page")
    print("1/1 match")
    path = os.path.join(a.repo, "constitution", "notes.json")
    data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"status": [], "notes": []}
    entry = {"provision": "Articles 104 à 108 (Titre XIII, Dispositions transitoires)", "state": "repealed",
             "by": "Loi constitutionnelle n° 2016-10 du 5 avril 2016, article 5", "date": "2016-04-05",
             "source": URL}
    data["status"] = [s for s in data.get("status", []) if s.get("provision") != entry["provision"]] + [entry]
    note = {"provision": "Titre XIII, Dispositions transitoires", "note": NOTE, "source": URL}
    data["notes"] = [n for n in data.get("notes", []) if n.get("note") != NOTE] + [note]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
