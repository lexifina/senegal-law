# Convention sur l'élimination de toutes les formes de discrimination à l'égard des femmes

Reference text: an instrument named by the Constitution (Préambule de la Constitution du 22 janvier 2001, partie intégrante de la Constitution). It is not this state's own legislation; it is
held here because the Constitution relies on it.

- Instrument: adopted by the United Nations General Assembly in resolution 34/180 of 18 December 1979, in force 3 September 1981; French text published by the United Nations (un.org, Division for the Advancement of Women).
- Text: <https://www.un.org/womenwatch/daw/cedaw/text/fconvention.htm>, retrieved 2026-12-10; sha256 of the page `b66d801a7a645656488eab94f0168109567b8b934db6a5a628ac1f58078a8a84`.
- Files: `art-001.md` to `art-030.md` (one per article), with `preamble.md`, `structure.md` and
  `closing.md` where the text has them. Every paragraph was checked against the page (122/122 match).
- Reproduce: save the page, then `python -X utf8 tools/constitution/intl_split.py <page> international/convention-on-the-elimination-of-all-forms-of-discrimination-against-women --title "Convention sur l'élimination de toutes les formes de discrimination à l'égard des femmes" --encoding cp1252 --start \^\\\*\{10\,\}\$ --end \^-\{5\,\}\$`
