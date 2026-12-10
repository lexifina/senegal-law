#!/usr/bin/env python3
"""Rebuild constitution/ (Constitution du 22 janvier 2001) and append its revisions since 2018.

Usage, from the root of a checkout of senegal-law:

    python tools/constitution/append.py SRC_DIR              # fetch, check and print the plan
    python tools/constitution/append.py SRC_DIR --commit     # also write constitution/ and commit

SRC_DIR receives the downloads (kept out of the repository). Standard library only; if
`pdftotext` (poppler) is on PATH, each transcription below is also diffed against the text
layer of its Journal officiel issue.

What it does:

1. Fetches the consolidated text of the Conseil constitutionnel (the Constitution as revised up
   to Loi constitutionnelle n° 2018-14), https://conseilconstitutionnel.sn/la-constitution/, in
   the copy archived on 2026-10-13 (the Council's site answered "Database Error" on 2026-12-10),
   and the four Journal officiel issues that print the later revisions (copies published by
   vie-publique.sn); checks every sha256.
2. Splits the consolidated text into preambule.md and one art-NNN.md per article (art-025-1.md
   for Article 25-1), and drops what the Council added to it: its notes ("Article premier de la
   loi constitutionnelle n° ... (JORS ...), article ..." and "NB : ..."), its remark in brackets
   in Article 43, the « » around revised text, and the headings of titles, which the files do
   not hold (as in the 2001 text); constitution/README.md lists them.
3. Applies the revisions in order; their texts, below, are transcribed from the Journal officiel.
4. With --commit, writes each version to constitution/ and commits it on the current HEAD: first
   a correction of the 2018 consolidation (commit 3eea26d had dropped every passage printed in
   the same paragraph as a note), then one commit per revision. The author is the text, at an
   address that cannot exist; the author date is noon Africa/Dakar (UTC+0) on the in-force date;
   the committer is Lexifina, dated now (or $GIT_COMMITTER_DATE).
"""
import difflib
import hashlib
import html.parser
import os
import re
import shutil
import subprocess
import sys
import urllib.request

CC_URL = 'https://conseilconstitutionnel.sn/la-constitution/'
CC_COPY = 'https://web.archive.org/web/20261013154949id_/https://conseilconstitutionnel.sn/la-constitution/'
VP = 'https://www.vie-publique.sn/docs/'
SOURCES = {
    'cc-la-constitution-20261013.html': (CC_COPY, '5f529d6a952536b2212a1c7f095dfb7d4189a62a1c77f46638dac43839ba6cb9'),
    'JO-7181-du-20-mai-2019.pdf': (VP + '0e81683f-a405-4a88-a7f1-f10a37b47382/JO-7181-du-20-mai-2019.pdf',
                                   '5fd440aba898906427fe5a37e76fa5703fa1433589aaa28262b6d67a2eb4b14e'),
    'JO-7483-du-22-decembre-2021.pdf': (VP + '372f81f8-30a4-4063-88ac-86ca76eebd9c/JO-7483-du-22-decembre-2021.pdf',
                                        'dde5f24e7af01b573152000aaf43b95b44879228635e56b9b729152145f59439'),
    'JO-7647-du-02-aout-2023.pdf': (VP + '7eec5ee6-1ef6-422f-abc5-559db6118cae/JO-7647-du-02-aout-2023.pdf',
                                    '473bd6f9ddc6f9f8ff45f2225376ef8efb09a0254bd6f4ada82d29b893d87f02'),
    'JO-7791-du-20-decembre-2024.pdf': (VP + 'ae885c5f-fec5-43db-b77a-6f7f8394df07/JO-7791-du-20-decembre-2024.pdf',
                                        '82d6f10582a649ada5a33845ae727fc385ac826a6e9b7cf6391d4ff72a5fd7e2'),
}
RETRIEVED = '2026-12-10'
LATEST_TITLE = "Constitution du 22 janvier 2001, telle que révisée jusqu'à la loi constitutionnelle n° 2024-15 du 19 décembre 2024"
STATUS = ("État au 2026-12-10 : aucune révision postérieure n'est en vigueur. La loi de révision n° 18/2026 adoptée le "
          "29 juin 2026 a été déclarée contraire à la Constitution (décision n° 6/C/2026 du 9 juillet 2026) ; la révision "
          "de l'article 37 adoptée le 17 août 2026 (proposition de loi n° 33/2026) doit être soumise au référendum "
          "(article 103), qui n'a pas eu lieu.")

# --- the consolidated text of the Conseil constitutionnel -------------------------------------

class _Paragraphs(html.parser.HTMLParser):
    """Collects <p> paragraphs as (text, all_bold)."""
    def __init__(self):
        super().__init__()
        self.out, self.buf, self.bold, self.depth, self.skip = [], None, [], 0, 0
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1
        elif tag == 'p':
            self.buf, self.bold = [], []
        elif tag in ('strong', 'b'):
            self.depth += 1
        elif tag == 'br' and self.buf is not None:
            self.buf.append('\n'); self.bold.append(self.depth > 0)
    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.skip -= 1
        elif tag in ('strong', 'b'):
            self.depth -= 1
        elif tag == 'p' and self.buf is not None:
            text = ''.join(self.buf)
            bold = all(b for t, b in zip(self.buf, self.bold) if t.strip())
            self.out.append((text, bold and bool(text.strip())))
            self.buf = None
    def handle_data(self, data):
        if self.buf is not None and not self.skip:
            self.buf.append(data); self.bold.append(self.depth > 0)


def clean(s):
    s = s.replace(' ', ' ').replace(' ', ' ').replace('’', "'").replace('‘', "'")
    return re.sub(r'[ \t]+', ' ', s).strip()


ART = re.compile(r'^«?\s*Article\s+(premier|\d+(?:-\d+)?)\s*»?\s*[.:]?$')
# A note of the Council: "Article premier de la loi constitutionnelle n° ... (JORS ...), article ... ."
# It runs to the first full stop that is followed by a capital, a quote mark, a dash or the end.
_END = r"(?:\.(?=\s*[«A-ZÉÈÀÂÎÔÛÇ\-–*])|$)"
NOTE = re.compile(
    r"NB\s*:\s*\(.*?\)\.?"
    r"|(?:(?:Article|article|Articles)\s+(?:premier|unique|\d+)\s+de\s+la\s+loi\s+constitutionnelle"
    r"|NB\s*:|– Dernier alinéa abrogé par|– un troisième tiret, ajouté)"
    r".*?" + _END, re.S)
REMARKS = ["(référence à supprimer, l'article 26 ne comportant plus depuis la réforme de 2016 les alinéas 2 à 5)",
           "(lire elle est saisie, s'agissant de l'Assemblée nationale)",
           "(lire elle, s'agissant de l'Assemblée nationale)"]
KEEP_QUOTES = {'001', '037'}   # « Un Peuple – Un But – Une Foi », the oath


def key_of(n):
    n = '1' if n == 'premier' else n
    a, _, b = n.partition('-')
    return '%03d' % int(a) + ('-' + b if b else '')


def label(key):
    if key == 'preambule':
        return 'Préambule'
    a, _, b = key.partition('-')
    return 'Article ' + ('premier' if a == '001' and not b else str(int(a)) + ('-' + b if b else ''))


def parse_cc(raw):
    p = _Paragraphs(); p.feed(raw)
    paras = [(clean(t), b) for t, b in p.out]
    start = next(i for i, (t, b) in enumerate(paras) if t == 'PREAMBULE')
    end = next(i for i, (t, b) in enumerate(paras) if t.startswith('TITRE XIII'))
    arts, headings, cur, notes, body = {'preambule': []}, [], 'preambule', 0, False
    for text, bold in paras[start + 1:end]:
        m = ART.match(text)
        if m:
            cur = key_of(m.group(1)); arts[cur] = []
            continue
        if text == 'Constitution du Sénégal':   # the Council's separator after the preamble
            body = True
            continue
        bare = ' '.join(text.replace('«', ' ').replace('»', ' ').split())
        if bare.startswith('TITRE') or ((body or cur != 'preambule') and not re.search(r'[a-zéèêàâîôûç]', bare)):
            bare = re.sub(r'^(TITRE (?:PREMIER|[IVXL]+(?: BIS|-\d)?)) (?!–)', r'\1 – ', bare)
            headings.append((cur, bare))   # a title, its name, or a sub-heading of Title II
            continue
        while True:
            m = NOTE.search(text)
            if not m:
                break
            text = (text[:m.start()] + ' ' + text[m.end():]).strip(); notes += 1
        for r in REMARKS:
            if r in text:
                text = text.replace(r, ''); notes += 1
        lines = []
        for line in text.split('\n'):   # a <br> ends an alinéa only after a stop, colon or semicolon
            line = re.sub(r'\s+,', ',', re.sub(r'\s+', ' ', line)).strip()
            if lines and not re.search(r'[.:;]\W*$', lines[-1]):
                lines[-1] += ' ' + line
            else:
                lines.append(line)
        lines = [l for l in lines if l not in ('', '.', '»', '».')]
        if cur == 'preambule' and lines and arts[cur] and not re.search(r'[.:;,]\W*$', arts[cur][-1]):
            arts[cur][-1] += ' ' + lines.pop(0)   # APPROUVE ET ADOPTE LA PRESENTE / CONSTITUTION ... (one sentence)
        arts[cur] += lines
    for key, lines in arts.items():
        if key not in KEEP_QUOTES:
            lines[:] = [re.sub(r'\s*»', '', re.sub(r'«\s*', '', l)).strip() for l in lines]
        arts[key] = [l for l in lines if l]
    # headings belong before the next article: move from "after key" to "before next key"
    order = list(arts)
    heads = []
    for after, h in headings:
        nxt = order[order.index(after) + 1] if after in order and order.index(after) + 1 < len(order) else None
        if heads and heads[-1][0] == nxt and re.fullmatch(r'TITRE (?:PREMIER|[IVXL]+(?: BIS|-\d)?)', heads[-1][1]) and not h.startswith('TITRE'):
            heads[-1] = (nxt, heads[-1][1] + ' – ' + h)   # "TITRE III" + "DU PRESIDENT DE LA REPUBLIQUE"
        else:
            heads.append((nxt, h))
    return arts, heads, notes

# --- the revisions, transcribed from the Journal officiel --------------------------------------

R2019 = {
    '040': ["Pendant la durée de la suppléance, les dispositions des articles 49, 51 et 103 ne sont pas applicables."],
    '043': ["Le Président de la République signe les ordonnances et les décrets."],
    '049': ["Le Président de la République nomme les membres du Gouvernement, fixe leurs attributions et met fin à leurs fonctions."],
    '050': ["Le Président de la République est détenteur du pouvoir réglementaire et dispose de l'Administration.",
            "Le Président de la République peut déléguer par décret certains pouvoirs aux ministres à l'exception des pouvoirs prévus aux articles 42, 46, 47, 49, 51, 52, 72, 73, 89 et 90."],
    '051': ["Le Président de la République peut, après avoir recueilli l'avis du Président de l'Assemblée nationale et du Conseil constitutionnel, soumettre tout projet de loi constitutionnelle au référendum.",
            "Il peut, après avoir recueilli l'avis des autorités indiquées ci-dessus, soumettre tout projet de loi au référendum.",
            "Les cours et tribunaux veillent à la régularité des opérations de référendum. Le Conseil constitutionnel en proclame les résultats."],
    '052': ["Lorsque les institutions de la République, l'indépendance de la Nation, l'intégrité du territoire national ou l'exécution des engagements internationaux sont menacées d'une manière grave et immédiate, et que le fonctionnement régulier des pouvoirs publics ou des institutions est interrompu, le Président de la République dispose de pouvoirs exceptionnels.",
            "Il peut, après en avoir informé la Nation par un message, prendre toute mesure tendant à rétablir le fonctionnement régulier des pouvoirs publics et des institutions et à assurer la sauvegarde de la Nation.",
            "Il ne peut, en vertu des pouvoirs exceptionnels, procéder à une révision constitutionnelle.",
            "L'Assemblée nationale se réunit de plein droit.",
            "Elle est saisie pour ratification, dans les quinze jours de leur promulgation, des mesures de nature législative mises en vigueur par le Président de la République. L'Assemblée nationale peut les amender ou les rejeter à l'occasion du vote de la loi de ratification. Ces mesures deviennent caduques si le projet de loi de ratification n'est pas déposé sur le bureau de l'Assemblée nationale dans ledit délai."],
    '053': ["Le Gouvernement comprend les ministres et les secrétaires d'Etat.",
            "Sa composition est fixée par décret."],
    '054': ["Le Gouvernement conduit et coordonne la politique de la Nation sous la direction du Président de la République.",
            "Les membres du Gouvernement sont responsables devant le Président de la République."],
    '055': ["La qualité de membre du Gouvernement est incompatible avec un mandat parlementaire et toute activité professionnelle publique ou privée rémunérée, sous réserve des dispositions prévues à l'article 56."],
    '056': ["Le député, nommé membre du Gouvernement, ne peut siéger à l'Assemblée nationale pendant la durée de ses fonctions ministérielles.",
            "Les modalités d'application du présent article sont fixées par une loi organique."],
    '057': ["Le Gouvernement est une institution collégiale et solidaire.",
            "Il assure l'exécution des lois et dispose par délégation du pouvoir réglementaire sous réserve des dispositions de l'article 43 de la Constitution."],
    '059': ["L'Assemblée représentative de la République du Sénégal porte le nom d'Assemblée nationale. Elle exerce le pouvoir législatif. Elle vote, seule, la loi, contrôle l'action du Gouvernement et évalue les politiques publiques.",
            "Les membres de l'Assemblée nationale portent le titre de député.",
            "Les députés sont élus au suffrage universel direct. Leur mandat est de cinq ans.",
            "Les Sénégalais de l'extérieur élisent des députés.",
            "Les cours et tribunaux veillent à la régularité de la campagne électorale et du scrutin dans les conditions déterminées par une loi organique.",
            "Une loi organique fixe le nombre des membres de l'Assemblée nationale, leurs indemnités, les conditions d'éligibilité, le régime des inéligibilités et des incompatibilités."],
    '063': ["A l'exception de la date d'ouverture de la première session de l'Assemblée nationale nouvellement élue, qui est fixée par le Président de la République, l'Assemblée nationale fixe la date d'ouverture et la durée de la session ordinaire unique du Parlement. Celles-ci sont toutefois régies par les règles ci-après.",
            "L'Assemblée se réunit de plein droit en une session ordinaire unique qui commence dans la première quinzaine du mois d'octobre et qui prend fin dans la seconde quinzaine du mois de juin de l'année suivante.",
            "Au cas où la session ordinaire ou une session extraordinaire est close sans que l'Assemblée nationale n'ait fixé la date d'ouverture de sa prochaine session ordinaire, celle-ci est fixée en temps utile par le Bureau de l'Assemblée nationale.",
            "Le Parlement est, en outre, réuni en session extraordinaire sur un ordre du jour déterminé, soit :",
            "* sur demande écrite de plus de la moitié des députés, adressée au Président de l'Assemblée nationale ;",
            "* sur décision du Président de la République.",
            "Toutefois, la durée de chaque session extraordinaire ne peut dépasser quinze jours.",
            "Les sessions extraordinaires sont closes sitôt l'ordre du jour épuisé."],
    '076': ["Les matières qui ne sont pas du domaine législatif en vertu de la présente Constitution ont un caractère réglementaire.",
            "Les textes de forme législative intervenus en ces matières peuvent être modifiés par décret si le Conseil constitutionnel, à la demande du Président de la République, a déclaré qu'ils ont un caractère réglementaire en vertu de l'alinéa précédent."],
    '080': ["L'initiative des lois appartient concurremment au Président de la République et aux députés."],
    '081': ["Les membres du Gouvernement peuvent être entendus à tout moment par l'Assemblée nationale et ses commissions. Ils peuvent se faire assister par des collaborateurs.",
            "Les commissions permanentes de l'Assemblée nationale peuvent entendre les directeurs généraux des établissements publics, des sociétés nationales et des agences d'exécution.",
            "Ces auditions et moyens de contrôle sont exercés dans les conditions déterminées par la loi organique portant Règlement intérieur de l'Assemblée nationale."],
    '082': ["Le Président de la République et les députés ont le droit d'amendement. Les amendements du Président de la République sont présentés par les membres du Gouvernement.",
            "Les propositions et amendements formulés par les députés ne sont pas recevables lorsque leur adoption aurait pour conséquence, soit une diminution des ressources publiques, soit la création ou l'aggravation d'une charge publique, à moins que ces propositions ou amendements ne soient assortis de propositions de recettes compensatrices.",
            "Toutefois, aucun article additionnel ni amendement à un projet de loi de finances ne peut être proposé par l'Assemblée nationale, sauf s'il tend à supprimer ou à réduire effectivement une dépense, à créer ou à accroître une recette.",
            "Si le Président de la République le demande, l'Assemblée nationale saisie se prononce par un seul vote sur tout ou partie du texte en discussion, en ne retenant que les amendements proposés ou acceptés par le Président de la République."],
    '083': ["S'il apparaît, au cours de la procédure législative, qu'une proposition ou un amendement n'est pas du domaine de la loi, les membres du Gouvernement peuvent opposer l'irrecevabilité.",
            "En cas de désaccord, le Conseil constitutionnel, à la demande du Président de la République ou de l'Assemblée nationale, statue dans les huit jours."],
    '084': ["L'inscription, par priorité, à l'ordre du jour de l'Assemblée nationale d'un projet ou d'une proposition de loi est de droit si le Président de la République en fait la demande."],
    '085': ["Les députés peuvent poser aux membres du Gouvernement, qui sont tenus d'y répondre, des questions écrites."],
    '086': ["Les députés peuvent poser aux membres du Gouvernement, qui sont tenus d'y répondre, des questions orales et des questions d'actualité. Les questions et les réponses y afférentes ne sont pas suivies de vote.",
            "Les membres du Gouvernement se présentent à l'Assemblée nationale, selon une périodicité à fixer d'accord parties, pour répondre aux questions d'actualité des députés."],
    '087': ["L'Assemblée nationale peut désigner, en son sein, des commissions d'enquête.",
            "La loi détermine les conditions d'organisation et de fonctionnement ainsi que les pouvoirs des commissions d'enquête."],
    '101': ["Le Président de la République n'est responsable des actes accomplis dans l'exercice de ses fonctions qu'en cas de haute trahison. Il ne peut être mis en accusation que par l'Assemblée nationale, statuant par un vote au scrutin secret, à la majorité des trois cinquièmes des membres la composant ; il est jugé par la Haute Cour de Justice.",
            "Les membres du Gouvernement sont pénalement responsables des actes accomplis dans l'exercice de leurs fonctions et qualifiés crimes ou délits au moment où ils ont été commis. Ils sont jugés par la Haute Cour de Justice.",
            "La procédure définie ci-dessus leur est applicable, ainsi qu'à leurs complices, dans le cas de complot contre la sûreté de l'Etat. Dans les cas prévus au présent alinéa, la Haute Cour est liée par la définition des crimes et délits ainsi que par la détermination des peines, telles qu'elles résultent des lois pénales en vigueur au moment où les faits ont été commis."],
    '103': ["L'initiative de la révision de la Constitution appartient concurremment au Président de la République et aux députés.",
            "Le projet ou la proposition de révision de la Constitution est adopté par l'Assemblée nationale selon la procédure prévue par l'article 71 de la présente Constitution.",
            "La révision est définitive après avoir été approuvée par référendum.",
            "Toutefois, le projet ou la proposition n'est pas présenté au référendum lorsque le Président de la République décide de le soumettre à l'Assemblée nationale.",
            "Dans ce cas, le projet ou la proposition n'est approuvé que s'il réunit la majorité des trois cinquièmes (3/5) des suffrages exprimés.",
            "Les articles 65 et 77 de la présente Constitution ne sont pas applicables aux lois constitutionnelles.",
            "La forme républicaine de l'Etat, le mode d'élection, la durée et le nombre de mandats consécutifs du Président de la République ne peuvent faire l'objet de révision.",
            "L'alinéa 7 du présent article ne peut être l'objet de révision."],
}

R2021 = {
    '040': ["Pendant la durée de la suppléance, les dispositions des articles 49, 51, 86 et 103 ne sont pas applicables."],
    '043': ["Le Président de la République signe les ordonnances et les décrets.",
            "Les actes du Président de la République, à l'exception de ceux qu'il accomplit en vertu des articles 45, 46, 47, 48, 49 alinéa 1, 52, 74, 76 alinéa 2, 79, 83, 89 et 90 sont contresignés par le Premier Ministre."],
    '049': ["Le Président de la République nomme le Premier Ministre et met fin à ses fonctions.",
            "Sur proposition du Premier Ministre, le Président de la République nomme les ministres et secrétaires d'Etat, fixe leurs attributions et met fin à leurs fonctions."],
    '050': ["Le Président de la République peut déléguer par décret certains pouvoirs au Premier Ministre ou aux autres membres du Gouvernement, à l'exception des pouvoirs prévus aux articles 42, 46, 47, 49, 51, 52, 72, 73, 89 et 90.",
            "Il peut en outre autoriser le Premier Ministre à prendre des décisions par décret."],
    '051': ["Le Président de la République peut, après avoir recueilli l'avis du Président de l'Assemblée nationale et du Conseil constitutionnel, soumettre tout projet de loi constitutionnelle au référendum.",
            "Il peut, sur proposition du Premier Ministre et après avoir recueilli l'avis des autorités indiquées ci-dessus, soumettre tout projet de loi au référendum.",
            "Les cours et tribunaux veillent à la régularité des opérations de référendum. Le Conseil constitutionnel en proclame les résultats."],
    '052': ["Lorsque les institutions de la République, l'indépendance de la Nation, l'intégrité du territoire national ou l'exécution des engagements internationaux sont menacées d'une manière grave et immédiate, et que le fonctionnement régulier des pouvoirs publics ou des institutions est interrompu, le Président de la République dispose de pouvoirs exceptionnels.",
            "Il peut, après en avoir informé la Nation par un message, prendre toute mesure tendant à rétablir le fonctionnement régulier des pouvoirs publics et des institutions et à assurer la sauvegarde de la Nation.",
            "Il ne peut, en vertu des pouvoirs exceptionnels, procéder à une révision constitutionnelle.",
            "L'Assemblée nationale se réunit de plein droit.",
            "Elle est saisie pour ratification, dans les quinze jours de leur promulgation, des mesures de nature législative mises en vigueur par le Président de la République. Elle peut les amender ou les rejeter à l'occasion du vote de la loi de ratification. Ces mesures deviennent caduques si le projet de loi de ratification n'est pas déposé sur le bureau de l'Assemblée nationale dans ledit délai.",
            "Elle ne peut être dissoute pendant l'exercice des pouvoirs exceptionnels. Lorsque ceux-ci sont exercés après la dissolution de l'Assemblée nationale, la date des scrutins fixée par le décret de dissolution ne peut être reportée, sauf cas de force majeure constaté par le Conseil constitutionnel."],
    '053': ["Le Gouvernement comprend le Premier Ministre, chef du Gouvernement, les ministres et les secrétaires d'Etat. Sa composition est fixée par décret.",
            "Le Gouvernement conduit et coordonne la politique de la Nation sous la direction du Premier Ministre. Il est responsable devant le Président de la République et devant l'Assemblée nationale dans les conditions prévues par les articles 85 et 86 de la Constitution."],
    '054': ["La qualité de membre du Gouvernement est incompatible avec un mandat parlementaire et toute activité professionnelle publique ou privée rémunérée, sous réserve des dispositions prévues à l'alinéa ci-dessous.",
            "Le député, nommé membre du Gouvernement, ne peut siéger à l'Assemblée nationale pendant la durée de ses fonctions ministérielles.",
            "Les modalités d'application du présent article sont fixées par une loi organique."],
    '055': ["Après sa nomination, le Premier Ministre fait sa déclaration de politique générale devant l'Assemblée nationale. Cette déclaration est suivie d'un débat qui peut, à la demande du Premier Ministre, donner lieu à un vote de confiance.",
            "En cas de vote de confiance, celle-ci est accordée à la majorité absolue des membres de l'Assemblée nationale."],
    '056': ["Le Gouvernement est une institution collégiale et solidaire. La démission ou la cessation des fonctions du Premier Ministre entraîne la démission de l'ensemble des membres du Gouvernement."],
    '057': ["Le Premier Ministre dispose de l'administration et nomme aux emplois civils déterminés par la loi.",
            "Il assure l'exécution des lois et dispose du pouvoir réglementaire sous réserve des dispositions de l'article 43 de la Constitution.",
            "Les actes réglementaires du Premier Ministre sont contresignés par les membres du Gouvernement chargés de leur exécution.",
            "Le Premier Ministre préside les Conseils interministériels. Il préside les réunions ministérielles ou désigne, à cet effet, un ministre.",
            "Il peut déléguer certains de ses pouvoirs aux ministres."],
    '059': ["L'Assemblée représentative de la République du Sénégal porte le nom d'Assemblée nationale. Elle exerce le pouvoir législatif. Elle vote, seule, la loi, contrôle l'action du Gouvernement et évalue les politiques publiques.",
            "Les membres de l'Assemblée nationale portent le titre de député.",
            "Les députés sont élus au suffrage universel direct. Leur mandat est de cinq ans ; il ne peut être abrégé que par dissolution de l'Assemblée nationale.",
            "Les Sénégalais de l'extérieur élisent des députés.",
            "Les cours et tribunaux veillent à la régularité de la campagne électorale et du scrutin dans les conditions déterminées par une loi organique.",
            "Une loi organique fixe le nombre des membres de l'Assemblée nationale, leurs indemnités, les conditions d'éligibilité, le régime des inéligibilités et des incompatibilités."],
    '063': ["A l'exception de la date d'ouverture de la première session de l'Assemblée nationale nouvellement élue, qui est fixée par le Président de la République, l'Assemblée nationale fixe la date d'ouverture et la durée de la session unique de l'Assemblée nationale. Celles-ci sont toutefois régies par les règles ci-après.",
            "L'Assemblée se réunit de plein droit en une session ordinaire unique qui commence dans la première quinzaine du mois d'octobre et qui prend fin dans la seconde quinzaine du mois de juin de l'année suivante.",
            "Au cas où la session ordinaire ou session extraordinaire est close sans que l'Assemblée nationale n'ait fixé la date d'ouverture de sa prochaine session ordinaire, celle-ci est fixée en temps utile par le bureau de l'Assemblée nationale.",
            "L'Assemblée nationale est, en outre, réunie en session extraordinaire sur un ordre du jour déterminé, soit :",
            "- sur demande écrite de plus de la moitié des députés, adressée au Président de l'Assemblée nationale ;",
            "- sur décision du Président de la République, seul ou sur proposition du Premier Ministre.",
            "Toutefois, la durée de chaque session extraordinaire ne peut dépasser quinze jours.",
            "Les sessions extraordinaires sont closes sitôt l'ordre du jour épuisé."],
    '076': ["Les matières qui ne sont pas du domaine législatif en vertu de la présente Constitution ont un caractère réglementaire.",
            "Les textes de forme législative intervenus en ces matières peuvent être modifiés par décret si le Conseil constitutionnel, à la demande du Président de la République ou du Premier Ministre, a déclaré qu'ils ont un caractère réglementaire en vertu de l'alinéa précédent."],
    '080': ["L'initiative des lois appartient concurremment au Président de la République, au Premier Ministre et aux députés."],
    '081': ["Le Premier Ministre et les autres membres du Gouvernement peuvent être entendus à tout moment par l'Assemblée nationale et ses commissions. Ils peuvent se faire assister par des collaborateurs.",
            "Les commissions permanentes de l'Assemblée nationale peuvent entendre les directeurs généraux des établissements publics, des sociétés nationales et des agences d'exécution.",
            "Ces auditions et moyens de contrôle sont exercés dans les conditions déterminées par la loi organique portant Règlement intérieur de l'Assemblée nationale."],
    '082': ["Le Président de la République, les députés et le Premier Ministre ont le droit d'amendement. Les amendements du Président de la République sont présentés par le Premier Ministre et les autres membres du Gouvernement.",
            "Les propositions et amendements formulés par les députés ne sont pas recevables lorsque leur adoption aurait pour conséquence, soit une diminution des ressources publiques, soit la création ou l'aggravation d'une charge publique, à moins que ces propositions ou amendements ne soient assortis de propositions de recettes compensatrices.",
            "Toutefois, aucun article additionnel ni amendement à un projet de lois de finances ne peut être proposé par l'Assemblée nationale, sauf s'il tende à supprimer ou à réduire effectivement une dépense, à créer ou à accroître une recette.",
            "Si le Gouvernement le demande, l'Assemblée saisie se prononce par un seul vote sur tout ou partie du texte en discussion en ne retenant que les amendements proposés ou acceptés par le Gouvernement."],
    '083': ["S'il apparaît, au cours de la procédure législative qu'une proposition ou un amendement n'est pas du domaine de la loi, le Premier Ministre et les autres membres du Gouvernement peuvent opposer l'irrecevabilité.",
            "En cas de désaccord, le Conseil constitutionnel, à la demande du Président de la République, de l'Assemblée nationale ou du Premier Ministre, statue dans les huit jours."],
    '084': ["L'inscription, par priorité, à l'ordre du jour de l'Assemblée nationale d'un projet ou d'une proposition de loi ou d'une déclaration de politique générale, est de droit si le Président de la République ou le Premier Ministre en fait la demande."],
    '085': ["Les députés peuvent poser au Premier Ministre et aux autres membres du Gouvernement, qui sont tenus d'y répondre, des questions écrites.",
            "Les députés peuvent poser au Premier Ministre et aux autres membres du Gouvernement, qui sont tenus d'y répondre, des questions orales et des questions d'actualité. Les questions ou les réponses y afférentes ne sont pas suivies de vote.",
            "Le Premier Ministre et les autres membres du Gouvernement se présentent à l'Assemblée nationale, selon une périodicité à fixer d'accord parties, pour répondre aux questions d'actualité des députés.",
            "L'Assemblée nationale peut désigner, en son sein, des commissions d'enquête.",
            "La loi détermine les conditions d'organisation et de fonctionnement ainsi que les pouvoirs des commissions d'enquête."],
    '086': ["Le Premier Ministre peut, après délibération du Conseil des ministres, décider de poser la question de confiance sur un programme ou une déclaration de politique générale. Le vote sur la question de confiance ne peut intervenir que deux jours francs après qu'elle a été posée.",
            "La confiance est refusée au scrutin public à la majorité absolue des membres composant l'Assemblée nationale. Le refus de confiance entraîne la démission collective du Gouvernement.",
            "L'Assemblée nationale peut provoquer la démission du Gouvernement par le vote d'une motion de censure.",
            "La motion de censure doit, à peine d'irrecevabilité, être revêtue de la signature d'un dixième des membres composant l'Assemblée nationale. Le vote de la motion de censure ne peut intervenir que deux jours francs après son dépôt sur le bureau de l'Assemblée nationale.",
            "La motion de censure est votée au scrutin public, à la majorité absolue des membres composant l'Assemblée nationale ; seuls sont recensés les votes favorables à la motion de censure. Si la motion de censure est adoptée, le Premier Ministre remet immédiatement la démission du Gouvernement au Président de la République. Une motion de censure ne peut être déposée au cours de la même session.",
            "Le Premier Ministre peut, après délibération du Conseil des ministres, engager la responsabilité du Gouvernement devant l'Assemblée nationale sur le vote d'un projet de loi de finances. Dans ce cas, ce projet est considéré comme adopté, sauf si une motion de censure, déposée dans les vingt-quatre heures qui suivent, est votée dans les conditions prévues à l'alinéa précédent. Le Premier Ministre peut, en outre, recourir à cette procédure pour un autre projet ou une proposition de loi par session."],
    '087': ["Le Président de la République peut, après avoir recueilli l'avis du Premier Ministre et celui du Président de l'Assemblée nationale, prononcer, par décret, la dissolution de l'Assemblée nationale.",
            "Toutefois, la dissolution ne peut intervenir durant les deux premières années de législature.",
            "Le décret de dissolution fixe la date du scrutin pour l'élection des députés. Le scrutin a lieu soixante jours au moins et quatre-vingt-dix jours au plus après la date de publication dudit décret.",
            "L'Assemblée nationale dissoute ne peut se réunir. Toutefois, le mandat des députés n'expire qu'à la date de la proclamation de l'élection des membres de la nouvelle Assemblée nationale."],
    '101': ["Le Président de la République n'est responsable des actes accomplis dans l'exercice de ses fonctions qu'en cas de haute trahison. Il ne peut être mis en accusation que par l'Assemblée nationale, statuant par un vote au scrutin secret, à la majorité des trois cinquièmes des membres la composant ; il est jugé par la Haute Cour de Justice.",
            "Le Premier Ministre et les autres membres du Gouvernement sont pénalement responsables des actes accomplis dans l'exercice de leurs fonctions et qualifiés crimes ou délits au moment où ils ont été commis. Ils sont jugés par la Haute Cour de Justice.",
            "La procédure définie ci-dessus leur est applicable, ainsi qu'à leurs complices, dans le cas de complot contre la sûreté de l'Etat. Dans les cas prévus au présent alinéa, la Haute Cour est liée par la définition des crimes et délits ainsi que par la détermination des peines, telles qu'elles résultent des lois pénales en vigueur au moment où les faits ont été commis."],
    '103': ["L'initiative de la révision de la Constitution appartient concurremment au Président de la République et aux députés.",
            "Le Premier Ministre peut proposer au Président de la République une révision de la Constitution.",
            "Le projet ou la proposition de révision de la Constitution doit être adoptée par l'Assemblée nationale selon la procédure prévue à l'article 71 de la présente Constitution. La révision est définitive après avoir été approuvée par référendum.",
            "Toutefois, le projet ou la proposition n'est pas présenté au référendum lorsque le Président de la République décide de le soumettre à l'Assemblée nationale.",
            "Dans ce cas, le projet ou la proposition n'est approuvé que s'il réunit la majorité des trois cinquièmes des suffrages exprimés.",
            "Les articles 65 et 77 de la présente Constitution ne sont pas applicables aux lois constitutionnelles.",
            "La forme républicaine de l'Etat, le mode d'élection, la durée et le nombre de mandats consécutifs du Président de la République ne peuvent faire l'objet de révision.",
            "L'alinéa 7 du présent article ne peut être l'objet d'une révision."],
}

R2023 = {
    '029': ["Les candidatures sont déposées au greffe du Conseil constitutionnel, soixante (60) jours francs au moins et soixante-quinze (75) jours francs au plus avant le premier tour du scrutin.",
            "Toutefois, en cas de décès d'un candidat, le dépôt de nouvelles candidatures est possible à tout moment et jusqu'à la veille du scrutin.",
            "Dans ce cas, les élections sont reportées à une nouvelle date par le Conseil constitutionnel.",
            "Les candidatures sont présentées par un parti politique ou une coalition de partis politiques légalement constitué ou par une personne indépendante.",
            "Pour être recevable, toute candidature doit être accompagnée :",
            "- soit de la signature d'électeurs représentant, au minimum, 0,6% et, au maximum, 0,8% du Fichier électoral général et étant domiciliés dans au moins sept (07) régions à raison de deux mille (2.000) au moins par région ;",
            "- soit de la signature d'élus représentant 8% des membres de l'Assemblée nationale ou 20% des chefs d'exécutif territorial.",
            "Un électeur ne peut parrainer qu'un candidat.",
            "Les modalités du contrôle des listes de parrainage sont fixées par la loi.",
            "Les candidats indépendants, comme les partis politiques, sont tenus de se conformer à l'article 4 de la présente Constitution. Chaque parti politique ou coalition de partis politiques ne peut présenter qu'une seule candidature."],
}

# JO n° 7791 is a scan without a text layer: transcribed from the page image.
R2024 = {
    '006': ["Les Institutions de la République sont :",
            "- le Président de la République ;",
            "- l'Assemblée nationale ;",
            "- le Gouvernement ;",
            "- le Conseil constitutionnel, la Cour suprême, la Cour des Comptes et les Cours et Tribunaux."],
}

BASE = dict(
    title="Constitution du 22 janvier 2001, telle que révisée jusqu'à la loi constitutionnelle n° 2018-14 du 11 mai 2018",
    author=('Constitution du 22 janvier 2001', 'constitution@jo.gouv.sn.invalid'),
    in_force='2018-05-16', supersedes='3eea26da1f8625ba20f06c1851c0d6122133f114')

REVISIONS = [
    dict(law='Loi constitutionnelle n° 2019-10', slug='loi-constitutionnelle-2019-10',
         full='Loi constitutionnelle n° 2019-10 du 14 mai 2019 portant révision de la Constitution',
         enacted='2019-05-14', published='2019-05-20', jo='JO n° 7181 du 2019-05-20', in_force='2019-05-23',
         basis='Loi n° 70-14 art. 2 (3e jour après le JO, prorogé des dimanches; date du numéro pour le dépôt)',
         pdf='JO-7181-du-20-mai-2019.pdf', act='lois/2019/loi-constitutionnelle-2019-10',
         set=R2019, delete=[],
         summary='abolishes the office of Prime Minister: the Government is led by the President; no motion of censure, '
                 'question of confidence or dissolution'),
    dict(law='Loi n° 2021-41', slug='loi-2021-41',
         full='Loi n° 2021-41 du 20 décembre 2021 portant révision de la Constitution',
         enacted='2021-12-20', published='2021-12-22', jo='JO n° 7483 du 2021-12-22', in_force='2021-12-24',
         basis='Loi n° 2021-21 art. 10 (un jour franc à compter de la publication au JO)',
         pdf='JO-7483-du-22-decembre-2021.pdf', act='lois/2021/loi-2021-41',
         set=R2021, delete=[],
         summary='restores the Prime Minister, the responsibility of the Government before the Assemblée nationale '
                 'and the power of dissolution'),
    dict(law='Loi n° 2023-13', slug='loi-2023-13',
         full='Loi n° 2023-13 du 02 août 2023 portant révision de la Constitution',
         enacted='2023-08-02', published='2023-08-02', jo='JO n° 7647 du 2023-08-02', in_force='2023-08-04',
         basis='Loi n° 2021-21 art. 10 (un jour franc à compter de la publication au JO)',
         pdf='JO-7647-du-02-aout-2023.pdf', act='lois/2023/loi-2023-13',
         set=R2023, delete=[],
         summary='rewrites Article 29 (presidential candidacies: sponsorship by 0.6 to 0.8% of voters, or by '
                 '8% of deputies or 20% of heads of local executives)'),
    dict(law='Loi constitutionnelle n° 2024-15', slug='loi-constitutionnelle-2024-15',
         full='Loi constitutionnelle n° 2024-15 du 19 décembre 2024 portant révision de la Constitution',
         enacted='2024-12-19', published='2024-12-20', jo='JO n° 7791 du 2024-12-20 (numéro spécial)', in_force='2024-12-22',
         basis='Loi n° 2021-21 art. 10 (un jour franc à compter de la publication au JO)',
         pdf='JO-7791-du-20-decembre-2024.pdf', act=None,
         set=R2024, delete=['066-1', '087-1'],
         summary='abolishes the Haut Conseil des Collectivités territoriales and the Conseil économique, social et '
                 'environnemental: new Article 6; Titles VI bis and VII-1 and Articles 66-1 and 87-1 removed'),
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 16), b''):
            h.update(b)
    return h.hexdigest()


def fetch(src):
    os.makedirs(src, exist_ok=True)
    for name, (url, digest) in SOURCES.items():
        path = os.path.join(src, name)
        if not os.path.exists(path):
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=120) as r, open(path, 'wb') as f:
                shutil.copyfileobj(r, f)
        got = sha256(path)
        if got != digest:
            sys.exit(f'{name}: sha256 {got}, expected {digest}')


def toks(s):
    s = s.replace('’', "'").replace('«', ' ').replace('»', ' ').replace(' ', ' ')
    s = re.sub(r'(\w)-\s*\n\s*(\w)', r'\1\2', s)          # words hyphenated at line ends
    return re.findall(r"\w+|[^\w\s]", s)


def check_jo(rev, src):
    """Diff the transcription with the JO text layer; return the passages that differ."""
    exe = shutil.which('pdftotext')
    if not exe:
        return None
    out = subprocess.run([exe, '-enc', 'UTF-8', os.path.join(src, rev['pdf']), '-'],
                         capture_output=True).stdout.decode('utf-8')
    if rev['full'].split(' du ')[0] not in out:   # a scan: no text layer for the law
        return None
    theirs = toks(out)
    missing = []
    for k in sorted(rev['set']):
        for para in rev['set'][k]:   # paragraph by paragraph: two-column pages can print them out of order
            mine = toks(para)
            sm = difflib.SequenceMatcher(None, theirs, mine, autojunk=False)
            missing += [f'{label(k)}: ' + ' '.join(mine[j1:j2]) for op, i1, i2, j1, j2 in sm.get_opcodes()
                        if op in ('insert', 'replace') and j2 > j1]
    return missing


def provisions(state):
    return sum(1 for k in state if k != 'preambule')


def readme(title, state, heads, sources):
    keys = [k for k in state if k != 'preambule']
    lines = [f'# {title}', '',
             'Préambule et ' + str(len(keys)) + ' articles : `preambule.md`, puis un fichier par article (`art-001.md` est '
             "l'article premier, `art-025-1.md` l'article 25-1). Un alinéa par ligne ; les intitulés des titres ne sont pas "
             'repris dans les fichiers, ils sont listés ci-dessous. Apostrophes droites.', '',
             'Sources (consultées le ' + RETRIEVED + ') :', '']
    lines += [f'- {s}' for s in sources]
    if title == LATEST_TITLE:
        lines += ['', STATUS]
    lines += ['', 'Intitulés :', '']
    for nxt, h in heads:
        if nxt in state:
            lines.append(f'- {h} (avant {label(nxt).lower() if nxt != "preambule" else "le préambule"})')
    return '\n'.join(lines) + '\n'


def write(state, heads, title, sources, root):
    d = os.path.join(root, 'constitution')
    for f in os.listdir(d):
        if f.endswith('.md'):
            os.remove(os.path.join(d, f))
    for k, paras in state.items():
        name = 'preambule.md' if k == 'preambule' else f'art-{k}.md'
        with open(os.path.join(d, name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(f'# {label(k)}\n' + '\n'.join(paras) + '\n')
    with open(os.path.join(d, 'README.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(readme(title, state, heads, sources))


def git(root, *args, env=None):
    e = dict(os.environ); e.update(env or {})
    r = subprocess.run(['git', '-c', 'user.name=Lexifina', '-c', 'user.email=senegal-law@lexifina.com', *args],
                       cwd=root, env=e, capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr)
    return r.stdout.strip()


def commit(root, author, date, message):
    git(root, 'add', '-A', 'constitution')
    env = {'GIT_AUTHOR_NAME': author[0], 'GIT_AUTHOR_EMAIL': author[1], 'GIT_AUTHOR_DATE': date + 'T12:00:00+0000',
           'GIT_COMMITTER_NAME': 'Lexifina', 'GIT_COMMITTER_EMAIL': 'senegal-law@lexifina.com'}
    p = subprocess.run(['git', '-c', 'user.name=Lexifina', '-c', 'user.email=senegal-law@lexifina.com',
                        'commit', '-q', '-F', '-'], cwd=root, input=message, text=True,
                       env={**os.environ, **env}, capture_output=True)
    if p.returncode:
        sys.exit(p.stderr + p.stdout)
    return git(root, 'rev-parse', 'HEAD')


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    src, do_commit, root = sys.argv[1], '--commit' in sys.argv, os.getcwd()
    fetch(src)
    raw = open(os.path.join(src, 'cc-la-constitution-20261013.html'), encoding='utf-8').read()
    state, heads, notes = parse_cc(raw)
    base_n = provisions(state)
    print(f'2018 consolidation: preamble + {base_n} articles, {notes} notes and remarks removed')
    cc_src = f'Conseil constitutionnel, texte consolidé : <{CC_URL}> (copie du 2026-10-13 : <{CC_COPY.replace("id_/", "/")}>), sha256 {SOURCES["cc-la-constitution-20261013.html"][1]}'
    sources = [cc_src]
    versions = [(None, dict(state), BASE['title'], list(sources))]
    for rev in REVISIONS:
        for k in rev['delete']:
            del state[k]
        new = dict(state)
        for k, paras in rev['set'].items():
            assert k in new, k
            new[k] = list(paras)
        state = new
        sources = sources + [f"{rev['full']}, {rev['jo']} : <{SOURCES[rev['pdf']][0]}>, sha256 {SOURCES[rev['pdf']][1]}"]
        title = f"Constitution du 22 janvier 2001, telle que révisée jusqu'à la {rev['full'][0].lower() + rev['full'][1:]}"
        title = title.replace(' portant révision de la Constitution', '')
        versions.append((rev, dict(state), title, sources))
        diff = check_jo(rev, src)
        print(f"{rev['law']}: {len(rev['set'])} articles set, {len(rev['delete'])} removed; "
              + ('no text layer (transcribed from the page image)' if diff is None else
                 f'{len(diff)} passages not matched in the JO text layer: {diff}'))
    if not do_commit:
        return
    for rev, st, title, srcs in versions:
        write(st, heads, title, srcs, root)
        if rev is None:
            msg = (f"Constitution du 22 janvier 2001: restore the text dropped from the 2018 consolidation\n\n"
                   f"Commit {BASE['supersedes'][:9]} removed the Conseil constitutionnel's editorial notes together with "
                   "the text printed in the same paragraph, so alinéas of Articles 7, 34, 41, 43, 50, 51, 52, 63, 64, 65, "
                   "66, 67, 82, 83, 95, 100 and 101 were missing; it also kept two notes (Articles 67 and 74), some "
                   "headings and some of the « » that mark revised text. This is the same consolidated text (to Loi "
                   "constitutionnelle n° 2018-14 du 11 mai 2018) taken again from the Council's page, without its notes "
                   "and its bracketed remarks (Articles 43 and 52); Articles 25-1, 25-2, 25-3, 66-1 and 87-1 now have "
                   "their own files, and the headings of titles are listed in the README.\n\n"
                   "Law: Constitution du 22 janvier 2001\nKind: constitution\nKind: correction\n"
                   f"Corrects: constitution {BASE['in_force']}..\nSupersedes: {BASE['supersedes']}\n"
                   "Reason: editorial notes were removed with the article text printed after them\n"
                   f"In-force: {BASE['in_force']}\n"
                   "In-force-basis: Loi n° 70-14 art. 2 applied to the JO of Loi constitutionnelle n° 2018-14 (JO n° 7094 du 2018-05-12), the newest revision the consolidated text applies\n"
                   f"Source: {CC_URL}\nSource-copy: {CC_COPY.replace('id_/', '/')}\n"
                   f"Source-sha256: {SOURCES['cc-la-constitution-20261013.html'][1]}\n"
                   "Source-name: Conseil constitutionnel du Sénégal, texte consolidé de la Constitution (notes removed)\n"
                   f"Act: constitution\nProvisions: {provisions(st)}\n")
            sha = commit(root, BASE['author'], BASE['in_force'], msg)
        else:
            changed = ', '.join(label(k) for k in sorted(rev['set']))
            removed = ', '.join(label(k) for k in rev['delete'])
            msg = (f"Constitution du 22 janvier 2001: {rev['law']}\n\n{rev['full']}\n\n"
                   f"It {rev['summary']}. Articles replaced: {changed}" + (f"; removed: {removed}" if removed else '')
                   + f". Text of the {rev['jo']}" + (', a scan, transcribed' if rev['act'] is None else ', text layer')
                   + f"; in force from {rev['in_force']}."
                   + (" No later revision is in force on 2026-12-10: the revision adopted on 29 June 2026 (loi n° 18/2026) "
                      "was declared contrary to the Constitution (Décision n° 6/C/2026 of 9 July 2026), and the revision of "
                      "Article 37 adopted on 17 August 2026 awaits a referendum." if rev is REVISIONS[-1] else '')
                   + "\n\n"
                   f"Law: {rev['law']}\nKind: constitution\nEnacted: {rev['enacted']}\nPublished: {rev['published']}\n"
                   f"Journal-officiel: {rev['jo']}\nIn-force: {rev['in_force']}\nIn-force-basis: {rev['basis']}\n"
                   f"Source: {SOURCES[rev['pdf']][0]}\nSource-sha256: {SOURCES[rev['pdf']][1]}\n"
                   "Source-name: Vie Publique Sénégal (vie-publique.sn), Journal officiel issue PDF\n"
                   + (f"Amending-act: {rev['act']}\n" if rev['act'] else '')
                   + f"Act: constitution\nProvisions: {provisions(st)}\n")
            sha = commit(root, (rev['law'], rev['slug'] + '@jo.gouv.sn.invalid'), rev['in_force'], msg)
        print(sha, title)


if __name__ == '__main__':
    main()
