"""International instruments named by a constitution, kept as reference texts under international/<name>/.

    python tools/constitution/intl_texts.py <instrument> <lang> [--src FILE] [--repo .]

instrument: achpr (African Charter on Human and Peoples' Rights, African Commission on Human and Peoples' Rights,
achpr.au.int), un-charter (Charter of the United Nations, un.org), udhr (Universal Declaration of Human Rights,
un.org). lang: en, fr, es or pt where the publisher has that language.

Reads the publisher's page (or --src, a saved copy of it), takes the text between the instrument's first heading
and its end, and writes international/<folder>/: preamble.md, art-NNN.md (one per article, "# Article N" then the
text, one paragraph per line of the source), closing.md (the text after the last article, where there is one)
and structure.md (the part, chapter and title headings, each with the article it precedes). The run checks that
every article from 1 to the last one occurs once and in order, that every line written occurs in the page text,
and prints "N/N match".
"""
import argparse
import html
import os
import re
import sys
import urllib.request

SOURCES = {
    ("achpr", "fr"): "https://achpr.au.int/fr/charter/charte-africaine-des-droits-de-lhomme-et-des-peuples",
    ("achpr", "en"): "https://achpr.au.int/en/charter/african-charter-human-and-peoples-rights",
    ("achpr", "pt"): "https://achpr.au.int/pt/charter/carta-africana-dos-direitos-humanos-e-dos-povos",
    ("un-charter", "fr"): "https://www.un.org/fr/about-us/un-charter/full-text",
    ("un-charter", "en"): "https://www.un.org/en/about-us/un-charter/full-text",
    ("un-charter", "es"): "https://www.un.org/es/about-us/un-charter/full-text",
    ("udhr", "fr"): "https://www.un.org/fr/about-us/universal-declaration-of-human-rights",
    ("udhr", "en"): "https://www.un.org/en/about-us/universal-declaration-of-human-rights",
    ("udhr", "es"): "https://www.un.org/es/about-us/universal-declaration-of-human-rights",
    ("udhr", "ar"): "https://www.un.org/ar/about-us/universal-declaration-of-human-rights",
    ("un-charter", "ar"): "https://www.un.org/ar/about-us/un-charter/full-text",
}
FOLDERS = {
    "achpr": "international/african-charter-on-human-and-peoples-rights",
    "un-charter": "international/charter-of-the-united-nations",
    "udhr": "international/universal-declaration-of-human-rights",
}
LAST = {"achpr": 68, "un-charter": 111, "udhr": 30}
START = {"achpr": r'<div class="post-body">', "un-charter": r'<h2[^>]*>\s*(Préambule|Preamble|Preámbulo|الديباجة)\s*</h2>',
         "udhr": r'<h2[^>]*>\s*(Préambule|Preamble|Preámbulo|الديباجة)\s*</h2>'}
END = {"achpr": r'RESERVATIONS AND DECLARATIONS|R[EÉ]SERVES ET D[EÉ]CLARATIONS|RESERVAS E DECLARA|<span class="field__label">',
       "un-charter": r'<h2[^>]*>(<br>|\s)*(Note on Amendments|Nota sobre las enmiendas)|</div>\s*</div>\s*</div></div></div>',
       "udhr": r'<div class="col-sm-3">'}
STRUCT = re.compile(r"(?i)^(PREMI[EÈ]RE|DEUXI[EÈ]ME|TROISI[EÈ]ME|FIRST|SECOND|THIRD|PRIMEIRA|SEGUNDA|TERCEIRA|PRIMERA|TERCERA)?\s*(PARTIE|PART|PARTE|CHAPITRE|CHAPTER|CAP[IÍ]TULO|TITRE|TITLE|T[IÍ]TULO)\b|^الفصل|^الباب|^القسم")
HEADLIKE = re.compile(r"(?i)^(premi[eè]re |deuxi[eè]me |troisi[eè]me )?(partie|part|parte|chapitre|chapter|cap[ií]tulo|titre|title|t[ií]tulo)\s+([IVXLC]+|\d+)\s*[.:]")
ART = re.compile(r"^(?:Article|ARTICLE|Artigo|ARTIGO|Artículo|ARTÍCULO|المادة)\s+(premier|primeiro|primero|1er|\d+)\s*[.º°]?\s*$")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=120).read().decode("utf-8")


def clean(s):
    s = html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def lines_of(chunk):
    """(text, is_heading) for each line of each h2-h4/p/li block, in order."""
    out = []
    for m in re.finditer(r"<(h[1-4]|p|li)\b[^>]*>(.*?)</\1>", chunk, re.S):
        tag, inner = m.groups()
        whole = bool(re.fullmatch(r"\s*<(strong|b)>.*</\1>\s*", inner, re.S)) and inner.count("<strong") <= 1
        for part in re.split(r"<br\s*/?>", inner):
            txt = clean(part)
            if not txt:
                continue
            strong = bool(re.fullmatch(r"\s*<(strong|b)>.*</\1>\s*", part.strip(), re.S)) if "<" in part else False
            out.append((txt, tag.startswith("h") or strong or whole or bool(HEADLIKE.match(txt))))
    return out


def split(instr, page):
    a = re.search(START[instr], page)
    b = re.search(END[instr], page[a.end():])
    chunk = page[a.start():a.end() + b.start()]
    lines = lines_of(chunk)
    pre, arts, order, closing, structure = [], {}, [], [], []
    cur, pending = None, []
    for txt, head in lines:
        m = ART.match(txt)
        if m:
            n = 1 if m.group(1) in ("premier", "primeiro", "primero", "1er") else int(m.group(1))
            cur = n
            order.append(n)
            arts[n] = [txt]
            for h in pending:
                structure.append((h, n))
            pending = []
            continue
        if head and cur is None and not pre and re.match(r"(?i)pr[ée]amb|الديباجة", txt):
            pre.append(txt)
            continue
        if head and cur is None and pre and not STRUCT.match(txt):
            pre.append(txt)
            continue
        if head and cur is not None and not STRUCT.match(txt) and not (cur == LAST[instr] and arts[cur][1:]):
            arts[cur].append(txt)
            continue
        if head and (cur is not None or pre) and not re.match(r"(?i)^(EN FOI|IN FAITH|EN FE|FAIT|DONE|ومصادقا|وإثباتا)", txt):
            if cur is not None and cur == LAST[instr] and order[-1] == LAST[instr] and arts[cur][1:]:
                closing.append(txt)
            else:
                pending.append(txt)
            continue
        if cur is None:
            pre.append(txt)
        elif cur == LAST[instr] and (closing or re.match(r"(?i)^(EN FOI|IN FAITH|EN FE|Adopt|ومصادقا|وإثباتا)", txt)):
            closing.append(txt)
        else:
            arts[cur].append(txt)
    closing = pending + closing if cur == LAST[instr] else closing
    return pre, arts, order, closing, structure, lines


def main(argv=None):
    ap = argparse.ArgumentParser(prog="intl_texts.py")
    ap.add_argument("instrument", choices=sorted(FOLDERS))
    ap.add_argument("lang")
    ap.add_argument("--src")
    ap.add_argument("--repo", default=".")
    a = ap.parse_args(argv)
    page = open(a.src, encoding="utf-8").read() if a.src else fetch(SOURCES[(a.instrument, a.lang)])
    pre, arts, order, closing, structure, lines = split(a.instrument, page)
    if order != list(range(1, LAST[a.instrument] + 1)):
        sys.exit("articles out of order or missing: %s" % order)
    files = {}
    if pre:
        head = pre[0] if re.match(r"(?i)pr[ée]amb|الديباجة", pre[0]) else "Préambule"
        body = pre[1:] if re.match(r"(?i)pr[ée]amb|الديباجة", pre[0]) else pre
        files["preamble.md"] = ["# " + head] + body
    for n in order:
        files["art-%03d.md" % n] = ["# " + arts[n][0]] + arts[n][1:]
    if closing:
        files["closing.md"] = ["# " + ("Clôture" if a.lang == "fr" else "Cierre" if a.lang == "es" else
                                       "Encerramento" if a.lang == "pt" else "الختام" if a.lang == "ar" else "Closing")] + closing
    if structure:
        files["structure.md"] = ["# Structure"] + ["- %s (before article %d)" % (h, n) for h, n in structure]
    folder = os.path.join(a.repo, FOLDERS[a.instrument])
    os.makedirs(folder, exist_ok=True)
    for name, body in files.items():
        with open(os.path.join(folder, name), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n\n".join(body) + "\n")
    written = [x for name, body in files.items() for x in body[1:]
               if name != "structure.md"] + [h for h, _ in structure]
    src = set(t for t, _ in lines)
    ok = sum(1 for x in written if x in src)
    print("%s %s: %d articles, %d files; %d/%d match; %d source lines" % (
        a.instrument, a.lang, len(order), len(files), ok, len(written), len(lines)))
    return 0 if ok == len(written) else 1


if __name__ == "__main__":
    sys.exit(main())
