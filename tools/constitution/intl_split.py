"""Split an official HTML page of a treaty/declaration into one Markdown file per article (lane 4 helper).

    python -X utf8 intl_split.py PAGE.html OUTDIR --title "..." [--encoding cp1252]
        [--start REGEX] [--end REGEX] [--part REGEX] [--keep-closing]

Reads the saved page, turns it into lines (block tags and <br> break lines), and takes the lines from the first
line matching --start (default: the first "Article premier|1er|1" heading's preamble is everything after the line
matching --start up to that heading) to the first line matching --end (exclusive). Then writes:
  preamble.md   the lines between --start and the first article heading (if any);
  art-NNN.md    "# Article N" and the article text; wrapped lines are joined into paragraphs (a new paragraph starts
                after a line ending in . : ; or before a line opening with "1.", "a)", "(a)", "-", "–");
  structure.md  part/chapter headings (lines matching --part) with the article each precedes;
  closing.md    the lines after the last article, when --keep-closing is given (otherwise they stay in it).
Checks that articles 1..N occur once each and in order, and that every paragraph written occurs in the page text
after whitespace normalisation; prints "N/N match". Standard library only.
"""
import argparse
import html
import os
import re

ART = re.compile(r"^Article\s*(premier|PREMIER|1er|\d+)(?:er)?\s*\.?$")


def page_lines(b):
    b = re.sub(r"<script.*?</script>|<style.*?</style>|<!--.*?-->", "", b, flags=re.S)
    b = re.sub(r"<br\s*/?>", "\n", b, flags=re.I)
    b = re.sub(r"</?(p|div|h\d|li|tr|section|article|blockquote|ul|ol|table)\b[^>]*>", "\n", b, flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", "", b))
    t = re.sub(r"[ \t\xa0 ]+", " ", t)
    return [l.strip() for l in t.split("\n") if l.strip()]


def norm(s):
    return re.sub(r"\s+", " ", s.replace("’", "'")).strip()


def paragraphs(lines):
    out = []
    for l in lines:
        new = (not out or re.search(r"[.:;]$", out[-1])
               or re.match(r"^(\d+\.|[a-z]\)|\([a-z0-9]+\)|[-–])\s", l))
        if new:
            out.append(l)
        else:
            out[-1] = out[-1] + " " + l
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page")
    ap.add_argument("out")
    ap.add_argument("--title", required=True)
    ap.add_argument("--encoding", default="utf-8")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", default=r"^\Z")
    ap.add_argument("--part", default=r"^(PREMI.RE|DEUXI.ME|TROISI.ME|QUATRI.ME|CINQUI.ME|SIXI.ME|Premi.re|Deuxi.me|Troisi.me)\s+PARTIE$|^(Premi.re|Deuxi.me|Troisi.me) partie$")
    ap.add_argument("--keep-closing", action="store_true")
    ap.add_argument("--closing-from", default=None, help="regex of the line that starts the closing part")
    a = ap.parse_args()
    lines = page_lines(open(a.page, encoding=a.encoding, errors="strict").read())
    s = next(i for i, l in enumerate(lines) if re.search(a.start, l))
    e = next((i for i in range(s + 1, len(lines)) if re.search(a.end, lines[i])), len(lines))
    body = lines[s + 1:e]
    pre, arts, parts, closing, cur, pend = [], {}, [], [], None, []
    for l in body:
        m = ART.match(l)
        if m:
            n = 1 if m.group(1).lower() in ("premier", "1er") else int(m.group(1))
            if n in arts or (arts and n != max(arts) + 1) or (not arts and n != 1):
                raise SystemExit("article order broken at %r" % l)
            cur = n
            arts[n] = []
            parts.extend((p, n) for p in pend)
            pend = []
        elif re.search(a.part, l):
            pend.append(l)
        elif a.closing_from and cur and re.search(a.closing_from, l) or closing:
            closing.append(l)
        elif cur is None:
            pre.append(l)
        else:
            arts[cur].append(l)
    os.makedirs(a.out, exist_ok=True)
    full = norm(" ".join(lines))
    written = []

    def put(name, head, paras):
        with open(os.path.join(a.out, name), "w", encoding="utf-8", newline="\n") as f:
            f.write("# %s\n\n%s\n" % (head, "\n\n".join(paras)))
        written.extend(paras)

    if pre:
        put("preamble.md", "Préambule", paragraphs(pre))
    for n in sorted(arts):
        put("art-%03d.md" % n, "Article %d" % n, paragraphs(arts[n]))
    if closing:
        put("closing.md", "Clause finale", paragraphs(closing))
    if parts:
        with open(os.path.join(a.out, "structure.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write("# Structure\n\n| Partie | Premier article |\n| --- | --- |\n")
            for p, n in parts:
                f.write("| %s | Article %d |\n" % (p, n))
            written.extend(p for p, _ in parts)
    ok = sum(1 for w in written if norm(w) in full)
    print("%s: %d articles; %d/%d match" % (a.title, len(arts), ok, len(written)))
    if ok != len(written):
        raise SystemExit("mismatch")


if __name__ == "__main__":
    main()
