"""Records in constitution/notes.json the United Nations human rights treaties Senegal has ratified or acceded to,
and the complaint procedures it has accepted, from the UN treaty body database (OHCHR), for the Preamble's
open-ended adherence to "the international instruments adopted by the United Nations".

    python -X utf8 tools/constitution/ratifications.py --repo DIR [--src FILE]

--src: a saved copy of the page; otherwise it is fetched. Rows of the two status tables for Senegal are read cell
by cell; a treaty is listed when its ratification/accession date cell is filled, a procedure when its acceptance cell
says OUI. Other keys of notes.json are kept. Standard library only.
"""
import argparse
import html
import json
import os
import re
import urllib.request

URL = "https://tbinternet.ohchr.org/_layouts/15/TreatyBodyExternal/Treaty.aspx?CountryID=153&Lang=FR"


def cells(tr):
    return [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", td))).strip()
            for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--src")
    a = ap.parse_args()
    page = (open(a.src, encoding="utf-8").read() if a.src else
            urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"}),
                                   timeout=60).read().decode("utf-8"))
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        c = cells(tr)
        if len(c) < 8 or c[0] != "Sénégal":
            continue
        if len(c) >= 13 and c[6]:
            out.append({"instrument": c[3], "code": c[4], "signature": c[5], "ratification_or_accession": c[6],
                        "entry_into_force": c[9], "source": URL})
        elif len(c) == 8 and c[5] == "OUI":
            out.append({"instrument": c[3], "code": c[4], "accepted": c[6], "source": URL})
    path = os.path.join(a.repo, "constitution", "notes.json")
    data = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"status": [], "notes": []}
    data["ratified_instruments"] = {
        "provision": "Préambule : adhésion « aux instruments internationaux adoptés par l'Organisation des Nations "
                     "Unies et l'Organisation de l'Unité africaine »",
        "scope": "United Nations human rights treaties and complaint procedures (OHCHR treaty body database); "
                 "instruments of the Organisation of African Unity / African Union not listed",
        "source": URL, "instruments": out}
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(len(out), "instruments")


if __name__ == "__main__":
    main()
