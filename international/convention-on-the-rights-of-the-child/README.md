# Convention relative aux droits de l'enfant

Reference text: an instrument named by the Constitution (Préambule de la Constitution du 22 janvier 2001, partie intégrante de la Constitution). It is not this state's own legislation; it is
held here because the Constitution relies on it.

- Instrument: adopted by the United Nations General Assembly in resolution 44/25 of 20 November 1989, in force 2 September 1990; French text published by UNICEF, the United Nations Children's Fund.
- Text: <https://www.unicef.org/fr/convention-droits-enfant/texte-convention>, retrieved 2026-12-10; sha256 of the page `43b00170d007093f7540dc3d69efed11c0e888fc8f428512176988a2c0e99493`.
- Files: `art-001.md` to `art-054.md` (one per article), with `preamble.md`, `structure.md` and
  `closing.md` where the text has them. Every paragraph was checked against the page (180/180 match).
- Reproduce: save the page, then `python -X utf8 tools/constitution/intl_split.py <page> international/convention-on-the-rights-of-the-child --title "Convention relative aux droits de l'enfant" --start \^Préambule\$ --end \^_\{5\,\}\$ --closing-from \^EN\ FOI\ DE\ QUOI`
