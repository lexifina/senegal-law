# Déclaration des Droits de l'Homme et du Citoyen de 1789

Reference text: an instrument named by the Constitution (Préambule de la Constitution du 22 janvier 2001, partie intégrante de la Constitution). It is not this state's own legislation; it is
held here because the Constitution relies on it.

- Instrument: adopted by the French National Constituent Assembly on 26 August 1789; French text as published by the Conseil constitutionnel of France.
- Text: <https://www.conseil-constitutionnel.fr/le-bloc-de-constitutionnalite/declaration-des-droits-de-l-homme-et-du-citoyen-de-1789>, retrieved 2026-12-10; sha256 of the page `37a699397069268c98846583a7cf85230912c22307b52dd1c31f1f9a174e0165`.
- Files: `art-001.md` to `art-017.md` (one per article), with `preamble.md`, `structure.md` and
  `closing.md` where the text has them. Every paragraph was checked against the page (19/19 match).
- Reproduce: save the page, then `python -X utf8 tools/constitution/intl_split.py <page> foreign/france/1789-declaration-des-droits-de-l-homme-et-du-citoyen --title "Déclaration des Droits de l'Homme et du Citoyen de 1789" --start \^Charte\ de\ l\'environnement\ de\ 2004\$ --end \^Inscription\ aux\ lettres`
