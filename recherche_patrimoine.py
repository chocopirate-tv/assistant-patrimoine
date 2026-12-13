import html
import re
import shutil
import subprocess
import time
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import requests

WIKIPEDIA_URL = "https://fr.wikipedia.org/w/api.php"
GALLICA_URL = "https://gallica.bnf.fr/SRU"
HAL_URL = "https://api.archives-ouvertes.fr/search/"
OPENALEX_URL = "https://api.openalex.org/works"

# Wikipédia demande un User-Agent identifiable pour accepter les requêtes.
HEADERS = {
    "User-Agent": "AssistantPatrimoine/0.1 (projet educatif; contact@example.com)"
}

# Namespaces utilisés par la réponse XML de Gallica.
GALLICA_NS = {
    "srw": "http://www.loc.gov/zing/srw/",
    "oai_dc": "http://www.openarchives.org/OAI/2.0/oai_dc/",
    "dc": "http://purl.org/dc/elements/1.1/",
}


def nettoyer_texte(texte):
    """Enlève les balises HTML et les caractères spéciaux."""
    texte = re.sub(r"<.*?>", "", texte)
    return html.unescape(texte)


# ---------------------------------------------------------------------------
# WIKIPÉDIA
# ---------------------------------------------------------------------------

def requete_wikipedia(params):
    """Appelle l'API Wikipédia, avec une petite attente si elle limite les requêtes."""
    for _ in range(3):
        reponse = requests.get(
            WIKIPEDIA_URL, params=params, headers=HEADERS, timeout=10
        )
        if reponse.status_code == 429:
            try:
                delai = int(reponse.headers.get("retry-after", 20))
            except (TypeError, ValueError):
                delai = 20
            delai = max(1, min(delai, 15))
            print(
                f"Wikipédia limite temporairement les requêtes. "
                f"J'attends {delai} secondes..."
            )
            time.sleep(delai)
            continue
        reponse.raise_for_status()
        return reponse.json()

    raise RuntimeError("Wikipédia ne répond pas pour le moment.")


def chercher_wikipedia(sujet, nombre=5):
    """Cherche des pages Wikipédia en français."""
    params = {
        "action": "query",
        "list": "search",
        "srsearch": sujet,
        "format": "json",
        "utf8": 1,
        "srlimit": nombre,
    }
    donnees = requete_wikipedia(params)
    return donnees["query"]["search"]


STOPWORDS = {
    "a", "au", "aux", "avec", "ce", "ces", "cet", "cette", "dans", "de",
    "des", "du", "elle", "en", "est", "et", "eux", "il", "ils", "je", "la",
    "le", "les", "leur", "leurs", "lui", "mais", "me", "mes", "moi", "mon",
    "ne", "nos", "notre", "nous", "on", "ou", "où", "par", "pas", "pour",
    "qu", "que", "quel", "quelle", "quels", "quelles", "qui", "sa", "se",
    "ses", "son", "sont", "sur", "ta", "te", "tes", "toi", "ton", "tu",
    "un", "une", "vos", "votre", "vous", "y", "été", "être", "avoir",
    "fait", "faire", "plus", "moins", "très", "tout", "tous", "toute",
    "toutes", "aussi", "comme", "dont", "lors", "ainsi", "avant", "après",
    "entre", "peut", "cela", "déjà", "encore", "si", "non", "oui",
}


def normaliser(texte):
    """Enlève les accents et met en minuscules pour comparer les mots."""
    texte = texte.lower()
    texte = unicodedata.normalize("NFD", texte)
    return "".join(
        caractere
        for caractere in texte
        if unicodedata.category(caractere) != "Mn"
    )


def mots_cles(texte):
    """Extrait les mots importants d'un texte."""
    mots = re.findall(r"[a-z0-9]{4,}", normaliser(texte))
    return {mot for mot in mots if mot not in STOPWORDS}


def decouper_en_sections(texte):
    """Découpe un article Wikipédia en sections (titre, contenu)."""
    sections = []
    titre = "Introduction"
    lignes = []

    for ligne in texte.split("\n"):
        if ligne.startswith("==") and ligne.endswith("=="):
            contenu = "\n".join(lignes).strip()
            if contenu:
                sections.append((titre, contenu))
            titre = ligne.strip("= ").strip()
            lignes = []
        else:
            lignes.append(ligne)

    contenu = "\n".join(lignes).strip()
    if contenu:
        sections.append((titre, contenu))

    return sections


def extraits_pertinents(texte, question, max_caracteres=8000):
    """Garde l'introduction et les passages liés à la question."""
    if not texte:
        return ""

    if not question:
        return texte[:max_caracteres]

    sections = decouper_en_sections(texte)
    if not sections:
        return texte[:max_caracteres]

    mots_question = mots_cles(question)
    introduction = sections[0][1][:2500]
    blocs = [introduction]
    total = len(introduction)

    # Les mots présents dans beaucoup de sections (le nom du sujet, par
    # exemple) sont moins importants que les mots spécifiques à la question.
    mots_sections = [
        mots_cles(titre + " " + contenu) for titre, contenu in sections[1:]
    ]
    frequence = {}
    for mots_section in mots_sections:
        for mot in mots_question & mots_section:
            frequence[mot] = frequence.get(mot, 0) + 1

    poids = {mot: 1 / nombre for mot, nombre in frequence.items()}

    candidats = []
    for index, ((titre, contenu), mots_section) in enumerate(
        zip(sections[1:], mots_sections), start=1
    ):
        communs = mots_question & mots_section
        score = sum(poids.get(mot, 0) for mot in communs)
        if score:
            candidats.append((score, index, titre, contenu))

    if not candidats:
        return texte[:max_caracteres]

    # On repère la section la plus liée à la question, puis on garde la
    # section précédente et les suivantes : cela conserve le fil du récit.
    meilleur = max(candidats, key=lambda element: element[0])
    index_depart = max(1, meilleur[1] - 1)

    for titre, contenu in sections[index_depart:]:
        bloc = f"== {titre} ==\n{contenu}"
        reste = max_caracteres - total
        if reste <= 200:
            break
        if len(bloc) > reste:
            bloc = bloc[:reste]
        blocs.append(bloc)
        total += len(bloc)
        if total >= max_caracteres:
            break

    return "\n\n".join(blocs)


def lire_wikipedia(titre):
    """Récupère l'introduction et le texte complet d'une page Wikipédia."""
    params = {
        "action": "query",
        "prop": "extracts",
        "explaintext": 1,
        "titles": titre,
        "format": "json",
        "utf8": 1,
        "redirects": 1,
    }
    donnees = requete_wikipedia(params)
    pages = donnees["query"]["pages"]
    page = next(iter(pages.values()))
    texte = page.get("extract", "")

    index = texte.find("\n==")
    if index != -1:
        resume = texte[:index].strip()
    else:
        resume = texte[:2000].strip()

    return resume, texte


def afficher_wikipedia(sujet):
    print("\n" + "=" * 60)
    print("📖 WIKIPÉDIA (aperçu général)")
    print("=" * 60)

    try:
        resultats = chercher_wikipedia(sujet)
    except requests.exceptions.HTTPError as erreur:
        if erreur.response is not None and erreur.response.status_code == 429:
            print(
                "Wikipédia limite temporairement les requêtes. "
                "Réessaie dans une minute."
            )
        else:
            print(f"Erreur avec Wikipédia : {erreur}")
        return None
    except requests.exceptions.RequestException as erreur:
        print(f"Impossible de contacter Wikipédia : {erreur}")
        return None
    except RuntimeError as erreur:
        print(erreur)
        return None

    if not resultats:
        print("Aucun résultat trouvé.")
        return None

    for i, resultat in enumerate(resultats, start=1):
        titre = resultat["title"]
        extrait = nettoyer_texte(resultat["snippet"])
        lien = "https://fr.wikipedia.org/wiki/" + titre.replace(" ", "_")

        print(f"{i}. {titre}")
        print(f"   {extrait}")
        print(f"   {lien}\n")

    premier_titre = resultats[0]["title"]
    print("-" * 60)
    print(f"Résumé de la première source : {premier_titre}")
    print("-" * 60)

    try:
        resume, texte = lire_wikipedia(premier_titre)
        print(resume)
    except (requests.exceptions.RequestException, RuntimeError) as erreur:
        resume = ""
        texte = ""
        print(f"Impossible de récupérer le résumé : {erreur}")

    return {
        "resultats": resultats,
        "premier_titre": premier_titre,
        "resume": resume,
        "texte": texte,
    }


# ---------------------------------------------------------------------------
# GALLICA (BnF)
# ---------------------------------------------------------------------------

def chercher_gallica(sujet, nombre=5):
    """Cherche des documents numérisés sur Gallica."""
    sujet_propre = sujet.replace('"', " ").strip()
    requete = (
        f'(dc.title all "{sujet_propre}") '
        f'or (dc.subject all "{sujet_propre}")'
    )
    params = {
        "operation": "searchRetrieve",
        "version": "1.2",
        "query": requete,
        "maximumRecords": str(nombre),
    }
    url = GALLICA_URL + "?" + urllib.parse.urlencode(params)

    # Gallica bloque parfois les requêtes Python "classiques".
    # On utilise curl : curl.exe sous Windows, curl sous Linux/macOS.
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if curl:
        commande = [
            curl,
            "-sS",
            "-L",
            "-A",
            (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0 Safari/537.36"
            ),
            "-H",
            "Accept: application/xml,text/xml,*/*;q=0.9",
            url,
        ]
        try:
            resultat = subprocess.run(
                commande,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as erreur:
            raise RuntimeError(
                "Impossible de lancer curl pour contacter Gallica."
            ) from erreur

        if resultat.returncode != 0:
            raise RuntimeError("Impossible de contacter Gallica pour le moment.")
        contenu = resultat.stdout
    else:
        # Repli si curl n'est pas installé sur le serveur.
        reponse = requests.get(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0 Safari/537.36"
                ),
                "Accept": "application/xml,text/xml,*/*;q=0.9",
            },
            timeout=30,
        )
        if reponse.status_code == 403:
            raise RuntimeError(
                "Gallica refuse temporairement les requêtes automatiques. "
                "Réessaie plus tard."
            )
        reponse.raise_for_status()
        contenu = reponse.text

    try:
        racine = ET.fromstring(contenu)
    except ET.ParseError as erreur:
        raise RuntimeError(
            "Gallica a renvoyé une réponse illisible (protection "
            "anti-robot). Réessaie plus tard."
        ) from erreur
    resultats = []

    for record in racine.findall(".//srw:record", GALLICA_NS):
        dc = record.find(".//oai_dc:dc", GALLICA_NS)
        if dc is None:
            continue

        titre = dc.findtext("dc:title", default="", namespaces=GALLICA_NS)
        createur = dc.findtext("dc:creator", default="", namespaces=GALLICA_NS)
        date = dc.findtext("dc:date", default="", namespaces=GALLICA_NS)
        description = dc.findtext(
            "dc:description", default="", namespaces=GALLICA_NS
        )

        lien = ""
        for identifiant in dc.findall("dc:identifier", GALLICA_NS):
            if identifiant.text and "gallica.bnf.fr/ark:/" in identifiant.text:
                lien = identifiant.text
                break

        types = [
            t.text for t in dc.findall("dc:type", GALLICA_NS) if t.text
        ]

        resultats.append(
            {
                "titre": titre,
                "createur": createur,
                "date": date,
                "description": description,
                "lien": lien,
                "types": types,
            }
        )

    return resultats


def afficher_gallica(sujet):
    print("\n" + "=" * 60)
    print("📚 GALLICA (documents historiques numérisés - BnF)")
    print("=" * 60)

    try:
        resultats = chercher_gallica(sujet)
    except (RuntimeError, ET.ParseError) as erreur:
        print(f"Erreur avec Gallica : {erreur}")
        return None

    if not resultats:
        print("Aucun document trouvé sur Gallica.")
        return None

    for i, resultat in enumerate(resultats, start=1):
        print(f"{i}. {resultat['titre']}")
        if resultat["createur"]:
            print(f"   Auteur : {resultat['createur']}")
        if resultat["date"]:
            print(f"   Date : {resultat['date']}")
        if resultat["description"]:
            print(f"   Description : {resultat['description']}")
        if resultat["types"]:
            print(f"   Type : {', '.join(resultat['types'])}")
        if resultat["lien"]:
            print(f"   Lien : {resultat['lien']}")
        print()

    print(
        "⚠️  Ces documents sont historiques : vérifie toujours "
        "la date, l'auteur et le contexte."
    )

    return resultats


# ---------------------------------------------------------------------------
# HAL (archives ouvertes françaises)
# ---------------------------------------------------------------------------

HAL_TYPES = {
    "ART": "article publié",
    "COMM": "communication",
    "POSTER": "poster",
    "THESE": "thèse",
    "HDR": "habilitation à diriger des recherches",
    "COUV": "chapitre d'ouvrage",
    "OUVRAGE": "ouvrage",
    "DOUV": "direction d'ouvrage",
    "RAPPORT": "rapport",
    "REPORT": "rapport",
    "MEM": "mémoire",
    "UNDEFINED": "document",
}


def premier_element(valeur):
    """Renvoie la première valeur d'une liste HAL, ou la valeur elle-même."""
    if isinstance(valeur, list):
        return valeur[0] if valeur else ""
    return valeur or ""


def chercher_hal(sujet, nombre=5):
    """Cherche des travaux académiques français dans HAL."""
    champs = (
        "title_s,authFullName_s,producedDateY_i,uri_s,"
        "abstract_s,docType_s,doiId_s"
    )

    docs = []
    # On essaie d'abord l'expression exacte, plus précise, puis le sujet brut.
    for requete in (f'"{sujet}"', sujet):
        params = {
            "q": requete,
            "fl": champs,
            "rows": nombre,
            "wt": "json",
        }
        reponse = requests.get(
            HAL_URL, params=params, headers=HEADERS, timeout=20
        )
        reponse.raise_for_status()
        docs = reponse.json().get("response", {}).get("docs", [])
        if docs:
            break

    resultats = []
    for doc in docs:
        titre = nettoyer_texte(premier_element(doc.get("title_s")))
        auteurs = doc.get("authFullName_s") or []
        annee = doc.get("producedDateY_i", "?")
        type_brut = doc.get("docType_s", "")
        type_lisible = HAL_TYPES.get(type_brut, type_brut)
        resume = nettoyer_texte(premier_element(doc.get("abstract_s")))
        lien = doc.get("uri_s", "")
        if not lien and doc.get("doiId_s"):
            lien = "https://doi.org/" + premier_element(doc.get("doiId_s"))

        resultats.append(
            {
                "titre": titre or "Sans titre",
                "auteurs": auteurs,
                "annee": annee,
                "type": type_lisible,
                "resume": resume,
                "lien": lien,
            }
        )

    return resultats


def afficher_hal(sujet):
    print("\n" + "=" * 60)
    print("🎓 HAL (archives ouvertes françaises)")
    print("=" * 60)

    try:
        resultats = chercher_hal(sujet)
    except requests.exceptions.RequestException as erreur:
        print(f"Impossible de contacter HAL : {erreur}")
        return None

    if not resultats:
        print("Aucun travail académique trouvé sur HAL.")
        return None

    for i, travail in enumerate(resultats, start=1):
        print(f"{i}. {travail['titre']}")
        if travail["auteurs"]:
            auteurs = travail["auteurs"]
            if len(auteurs) > 3:
                auteurs_texte = ", ".join(auteurs[:3]) + " et al."
            else:
                auteurs_texte = ", ".join(auteurs)
            print(f"   Auteur(s) : {auteurs_texte}")
        print(f"   Année : {travail['annee']} | Type : {travail['type']}")
        if travail["resume"]:
            extrait = travail["resume"][:300]
            if len(travail["resume"]) > 300:
                extrait += "..."
            print(f"   Résumé : {extrait}")
        if travail["lien"]:
            print(f"   Lien : {travail['lien']}")
        print()

    print(
        "⚠️  Ces travaux sont des prépublications ou publications "
        "académiques : vérifie l'auteur, l'année et la revue."
    )

    return resultats


# ---------------------------------------------------------------------------
# OPENALEX (recherche académique internationale)
# ---------------------------------------------------------------------------

def chercher_openalex(sujet, nombre=5):
    """Cherche des travaux académiques récents sur OpenAlex."""
    params = {
        "search": sujet,
        "filter": "from_publication_date:2000-01-01",
        "per-page": nombre,
    }

    for tentative in range(2):
        reponse = requests.get(
            OPENALEX_URL, params=params, headers=HEADERS, timeout=20
        )
        if reponse.status_code == 429:
            if tentative == 0:
                time.sleep(3)
                continue
            raise RuntimeError(
                "OpenAlex limite temporairement les requêtes "
                "(quota gratuit atteint). Réessaie plus tard."
            )
        reponse.raise_for_status()
        break

    donnees = reponse.json()
    resultats = donnees.get("results", [])

    # Si aucun résultat récent, on élargit la recherche à toutes les années.
    if not resultats:
        params.pop("filter", None)
        reponse = requests.get(
            OPENALEX_URL, params=params, headers=HEADERS, timeout=20
        )
        reponse.raise_for_status()
        donnees = reponse.json()
        resultats = donnees.get("results", [])

    return resultats


def reconstruire_resume_openalex(travail):
    """Reconstruit le résumé à partir de l'index inversé d'OpenAlex."""
    index = travail.get("abstract_inverted_index")
    if not index:
        return ""

    positions = []
    for mot, indices in index.items():
        for position in indices:
            positions.append((position, mot))

    positions.sort(key=lambda element: element[0])
    return " ".join(mot for _, mot in positions)


def afficher_openalex(sujet):
    print("\n" + "=" * 60)
    print("🎓 OPENALEX (travaux académiques récents)")
    print("=" * 60)

    try:
        resultats = chercher_openalex(sujet)
    except requests.exceptions.RequestException as erreur:
        print(f"Impossible de contacter OpenAlex : {erreur}")
        return None
    except RuntimeError as erreur:
        print(erreur)
        return None

    if not resultats:
        print("Aucun travail académique trouvé.")
        return None

    for i, travail in enumerate(resultats, start=1):
        titre = (
            travail.get("display_name")
            or travail.get("title")
            or "Sans titre"
        )

        auteurs = [
            a["author"]["display_name"]
            for a in travail.get("authorships", [])
            if a.get("author", {}).get("display_name")
        ]
        if len(auteurs) > 3:
            auteurs_texte = ", ".join(auteurs[:3]) + " et al."
        else:
            auteurs_texte = ", ".join(auteurs)

        annee = travail.get("publication_year", "?")
        citations = travail.get("cited_by_count", 0)
        type_travail = travail.get("type", "")

        lien = travail.get("doi")
        if not lien:
            lien = (
                travail.get("primary_location", {}) or {}
            ).get("landing_page_url")
        if not lien:
            lien = travail.get("id", "")

        print(f"{i}. {titre}")
        if auteurs_texte:
            print(f"   Auteur(s) : {auteurs_texte}")
        print(
            f"   Année : {annee} | Citations : {citations} "
            f"| Type : {type_travail}"
        )
        if lien:
            print(f"   Lien : {lien}")
        print()

    print(
        "⚠️  Vérifie la revue, l'année et le nombre de citations "
        "avant de citer un travail."
    )

    return resultats


# ---------------------------------------------------------------------------
# PROGRAMME PRINCIPAL
# ---------------------------------------------------------------------------

def slugifier(texte):
    """Transforme un sujet en nom de fichier simple."""
    texte = texte.strip().lower()
    texte = re.sub(r"[^\w\-]+", "_", texte, flags=re.UNICODE)
    return texte.strip("_")[:60] or "recherche"


def construire_dossier(sujet, question, wikipedia, gallica, hal, openalex):
    """Construit le contenu Markdown d'un dossier de recherche."""
    lignes = [
        f"# Dossier de recherche : {sujet}",
        "",
        f"**Date :** {date.today().strftime('%d/%m/%Y')}",
        "",
    ]

    if question:
        lignes.extend([f"**Question de recherche :** {question}", ""])

    lignes.extend(["## 1. Wikipédia", ""])

    if wikipedia:
        lignes.append(f"**Source principale :** {wikipedia['premier_titre']}")
        lignes.append("")
        lignes.append("### Résumé")
        lignes.append("")
        lignes.append(wikipedia["resume"] or "Résumé indisponible.")
        lignes.append("")

        extraits = extraits_pertinents(
            wikipedia.get("texte", ""), question, max_caracteres=8000
        )
        if extraits:
            lignes.append("### Extraits de l'article")
            lignes.append("")
            lignes.append(extraits)
            lignes.append("")

        lignes.append("### Autres résultats")
        lignes.append("")
        for resultat in wikipedia["resultats"]:
            titre = resultat["title"]
            lien = "https://fr.wikipedia.org/wiki/" + titre.replace(" ", "_")
            extrait = nettoyer_texte(resultat["snippet"])
            lignes.append(f"- **{titre}** — {lien}")
            lignes.append(f"  - {extrait}")
        lignes.append("")
    else:
        lignes.append("Aucun résultat Wikipédia.")
        lignes.append("")

    lignes.extend(["## 2. Gallica (BnF)", ""])
    if gallica:
        for resultat in gallica:
            lignes.append(f"### {resultat['titre']}")
            lignes.append("")
            if resultat["createur"]:
                lignes.append(f"- **Auteur :** {resultat['createur']}")
            if resultat["date"]:
                lignes.append(f"- **Date :** {resultat['date']}")
            if resultat["types"]:
                lignes.append(f"- **Type :** {', '.join(resultat['types'])}")
            if resultat["lien"]:
                lignes.append(f"- **Lien :** {resultat['lien']}")
            if resultat["description"]:
                lignes.append(f"- **Description :** {resultat['description']}")
            lignes.append("")
    else:
        lignes.append("Aucun document Gallica.")
        lignes.append("")

    lignes.extend(["## 3. HAL (archives ouvertes françaises)", ""])
    if hal:
        for travail in hal:
            lignes.append(f"### {travail['titre']}")
            lignes.append("")
            if travail["auteurs"]:
                auteurs = travail["auteurs"]
                if len(auteurs) > 3:
                    auteurs_texte = ", ".join(auteurs[:3]) + " et al."
                else:
                    auteurs_texte = ", ".join(auteurs)
                lignes.append(f"- **Auteur(s) :** {auteurs_texte}")
            lignes.append(f"- **Année :** {travail['annee']}")
            lignes.append(f"- **Type :** {travail['type']}")
            if travail["lien"]:
                lignes.append(f"- **Lien :** {travail['lien']}")
            if travail["resume"]:
                lignes.append(f"- **Résumé :** {travail['resume']}")
            lignes.append("")
    else:
        lignes.append("Aucun travail académique sur HAL.")
        lignes.append("")

    lignes.extend(["## 4. OpenAlex (recherche académique internationale)", ""])
    if openalex:
        for travail in openalex:
            titre = (
                travail.get("display_name")
                or travail.get("title")
                or "Sans titre"
            )
            auteurs = [
                a["author"]["display_name"]
                for a in travail.get("authorships", [])
                if a.get("author", {}).get("display_name")
            ]
            auteurs_texte = ", ".join(auteurs[:3])
            if len(auteurs) > 3:
                auteurs_texte += " et al."

            annee = travail.get("publication_year", "?")
            citations = travail.get("cited_by_count", 0)
            type_travail = travail.get("type", "")
            lien = travail.get("doi")
            if not lien:
                lien = (
                    travail.get("primary_location", {}) or {}
                ).get("landing_page_url")
            if not lien:
                lien = travail.get("id", "")

            lignes.append(f"### {titre}")
            lignes.append("")
            if auteurs_texte:
                lignes.append(f"- **Auteur(s) :** {auteurs_texte}")
            lignes.append(f"- **Année :** {annee}")
            lignes.append(f"- **Citations :** {citations}")
            lignes.append(f"- **Type :** {type_travail}")
            resume = reconstruire_resume_openalex(travail)
            if resume:
                lignes.append(f"- **Résumé :** {resume}")
            if lien:
                lignes.append(f"- **Lien :** {lien}")
            lignes.append("")
    else:
        lignes.append("Aucun travail académique.")
        lignes.append("")

    lignes.extend(
        [
            "## 5. Comparaison et notes",
            "",
            "- Wikipédia : aperçu général, utile pour comprendre le sujet.",
            "- Gallica : documents historiques numérisés, utile pour les sources.",
            "- HAL : travaux académiques français, utile pour approfondir.",
            "- OpenAlex : travaux académiques internationaux récents.",
            "",
            "### Points à vérifier",
            "",
            "- [ ] Les dates des sources",
            "- [ ] Les auteurs et leurs affiliations",
            "- [ ] Les contradictions entre les sources",
            "- [ ] La bibliographie finale",
            "",
        ]
    )

    return "\n".join(lignes)


def sauvegarder_dossier(sujet, question, wikipedia, gallica, hal, openalex):
    """Enregistre le dossier de recherche au format Markdown."""
    dossier = Path(__file__).parent / "dossiers"
    dossier.mkdir(exist_ok=True)

    nom_fichier = f"dossier_{slugifier(sujet)}_{date.today().isoformat()}.md"
    chemin = dossier / nom_fichier
    contenu = construire_dossier(
        sujet, question, wikipedia, gallica, hal, openalex
    )
    chemin.write_text(contenu, encoding="utf-8")
    return chemin


LIVRABLES = {
    "synthese": "Synthèse historique",
    "exposition": "Panneaux d'exposition",
    "livret": "Livret de visite",
    "subvention": "Dossier de subvention",
    "article": "Article pour bulletin ou site web",
}


def instructions_livrable(livrable, question):
    """Retourne les consignes de format adaptées au livrable choisi."""
    if livrable == "exposition":
        return [
            "FORMAT ATTENDU — PANNEAUX D'EXPOSITION :",
            "- Un titre d'exposition et un sous-titre.",
            "- 4 à 6 panneaux maximum.",
            "- Pour chaque panneau : un titre court, un texte de 120 à "
            "180 mots en langage clair, et 1 à 3 faits marquants.",
            "- Propose pour chaque panneau une légende de document ou "
            "d'image à rechercher (sans inventer d'image).",
            "- Termine par un panneau « Sources et crédits » avec les "
            "références.",
            "- Public : visiteurs non spécialistes. Phrases courtes, "
            "jargon expliqué.",
        ]

    if livrable == "livret":
        return [
            "FORMAT ATTENDU — LIVRET DE VISITE :",
            "- Un titre de livret et une introduction de 80 à 120 mots.",
            "- Un parcours en 5 à 8 étapes, dans un ordre logique de visite.",
            "- Pour chaque étape : un titre, un texte de 70 à 120 mots, "
            "puis « À observer » (1 à 2 phrases) et « À savoir » "
            "(un détail sourcé).",
            "- Ajoute une section pratique (durée, accessibilité, "
            "conseils) en écrivant [À compléter] pour les informations "
            "que tu ne connais pas.",
            "- Termine par les sources.",
            "- Public : visiteurs et adhérents. Ton chaleureux et "
            "accessible.",
        ]

    if livrable == "subvention":
        return [
            "FORMAT ATTENDU — DOSSIER DE SUBVENTION :",
            "- Structurer en sections : 1. Présentation du projet, "
            "2. Contexte et besoin, 3. Objectifs, 4. Contenu scientifique "
            "et sources, 5. Publics et accessibilité, 6. Partenaires et "
            "moyens, 7. Budget prévisionnel, 8. Évaluation et indicateurs.",
            "- Pour chaque section, rédige un texte argumenté et sobre, "
            "utilisable par une association.",
            "- N'invente aucun partenaire, aucun montant, aucune date de "
            "projet : écris [À compléter] à la place.",
            "- Valorise le sérieux documentaire : sources citées, "
            "incertitudes signalées, relecture par des bénévoles.",
            "- Termine par une bibliographie.",
        ]

    if livrable == "article":
        return [
            "FORMAT ATTENDU — ARTICLE POUR BULLETIN OU SITE WEB :",
            "- Un titre accrocheur et un sous-titre.",
            "- Un article de 800 à 1 000 mots, en 3 parties avec "
            "intertitres.",
            "- Une introduction qui part d'un élément concret : un lieu, "
            "un document, une question.",
            "- Des citations courtes et sourcées [W1], [H1], etc.",
            "- Une conclusion ouverte sur le patrimoine local et les "
            "enjeux actuels.",
            "- Termine par « Pour aller plus loin » avec les sources.",
            "- Public : lecteurs d'un bulletin associatif ou d'un site "
            "local.",
        ]

    if question:
        return [
            "FORMAT ATTENDU :",
            "- Introduction qui reformule la question et annonce la réponse",
            "- Développement en 3 parties maximum, avec des titres",
            "- Points de convergence entre les sources",
            "- Points de débat ou incertitudes",
            "- Conclusion",
            "- Bibliographie finale avec les liens",
        ]

    return [
        "FORMAT ATTENDU :",
        "- Introduction (3 à 5 phrases)",
        "- Développement en 3 parties maximum, avec des titres",
        "- Points de convergence entre les sources",
        "- Points de débat ou incertitudes",
        "- Conclusion",
        "- Bibliographie finale avec les liens",
    ]


def construire_prompt(
    sujet, question, wikipedia, gallica, hal, openalex, livrable="synthese"
):
    """Prépare un prompt prêt à coller dans ChatGPT ou Claude."""
    lignes = [
        "INSTRUCTION PRIORITAIRE : que ce texte soit collé dans la",
        "conversation ou joint comme fichier .txt, applique immédiatement",
        "les consignes ci-dessous. Ne demande aucune confirmation et ne",
        "résume pas ce fichier : rédige directement le livrable demandé.",
        "",
        "Tu es un assistant de recherche historique rigoureux.",
        "Ta mission est de produire un livrable documenté en français, "
        "adapté au format demandé.",
        "Tu recevras un dossier documentaire : ne le résume pas et ne le "
        "décris pas. Utilise-le pour répondre à la question posée.",
        "Ne commence pas ta réponse par « Le dossier… » ou « Ce dossier… ».",
        "",
        f"SUJET : {sujet}",
        "",
    ]

    if question:
        lignes.extend([f"QUESTION DE RECHERCHE : {question}", ""])

    lignes.extend(
        [
            f"LIVRABLE DEMANDÉ : {LIVRABLES.get(livrable, 'Synthèse historique')}",
            "",
        ]
    )

    lignes.extend(
        [
            "RÈGLES :",
            "1. Utilise en priorité les sources fournies ci-dessous.",
            "2. Ne jamais inventer une source, une date ou un auteur.",
            "3. Cite chaque information importante avec [W1], [G1], [H1], [O1], etc.",
            "4. Compare les sources : signale les convergences et les contradictions.",
            "5. Distingue clairement les faits bien établis, les hypothèses et les débats.",
            "6. Tiens compte de la date et de la nature de chaque source.",
            "7. Ne recopie pas Wikipédia mot à mot : reformule et structure.",
            "8. Si une information manque, dis-le au lieu de l'inventer.",
        ]
    )

    if question:
        lignes.append(
            "9. Réponds précisément à la question de recherche : "
            "chaque partie doit contribuer à y répondre."
        )
        lignes.append(
            "10. Les extraits et résumés fournis sont des sources "
            "exploitables : appuie-toi dessus pour répondre. Rédige "
            "directement le livrable demandé. Si les documents "
            "primaires (Gallica) n'ont pas été lus, précise-le, mais "
            "exploite pleinement Wikipédia et les résumés académiques."
        )

    lignes.extend(["", *instructions_livrable(livrable, question), "", "SOURCES :", ""])

    if wikipedia:
        lignes.append(f"[W1] Wikipédia — {wikipedia['premier_titre']}")
        lignes.append("Type : encyclopédie collaborative")
        extraits = extraits_pertinents(
            wikipedia.get("texte", ""), question, max_caracteres=12000
        )
        if extraits:
            lignes.append("Extraits de l'article (sélectionnés) :")
            lignes.append(extraits)
        else:
            lignes.append(
                "Résumé : " + (wikipedia["resume"] or "Résumé indisponible.")
            )
        lignes.append("")

        for i, resultat in enumerate(wikipedia["resultats"][1:], start=2):
            titre = resultat["title"]
            lien = "https://fr.wikipedia.org/wiki/" + titre.replace(" ", "_")
            extrait = nettoyer_texte(resultat["snippet"])
            lignes.append(f"[W{i}] Wikipédia — {titre}")
            lignes.append(f"Extrait : {extrait}")
            lignes.append(f"Lien : {lien}")
            lignes.append("")

    if gallica:
        for i, resultat in enumerate(gallica, start=1):
            lignes.append(f"[G{i}] Gallica (BnF) — {resultat['titre']}")
            if resultat["createur"]:
                lignes.append(f"Auteur : {resultat['createur']}")
            if resultat["date"]:
                lignes.append(f"Date : {resultat['date']}")
            if resultat["types"]:
                lignes.append(f"Type : {', '.join(resultat['types'])}")
            if resultat["description"]:
                lignes.append(f"Description : {resultat['description']}")
            if resultat["lien"]:
                lignes.append(f"Lien : {resultat['lien']}")
            lignes.append("")

    if hal:
        for i, travail in enumerate(hal, start=1):
            lignes.append(f"[H{i}] HAL — {travail['titre']}")
            if travail["auteurs"]:
                auteurs = travail["auteurs"]
                if len(auteurs) > 3:
                    auteurs_texte = ", ".join(auteurs[:3]) + " et al."
                else:
                    auteurs_texte = ", ".join(auteurs)
                lignes.append(f"Auteur(s) : {auteurs_texte}")
            lignes.append(f"Année : {travail['annee']}")
            lignes.append(f"Type : {travail['type']}")
            if travail["resume"]:
                lignes.append(f"Résumé : {travail['resume']}")
            if travail["lien"]:
                lignes.append(f"Lien : {travail['lien']}")
            lignes.append("")

    if openalex:
        for i, travail in enumerate(openalex, start=1):
            titre = (
                travail.get("display_name")
                or travail.get("title")
                or "Sans titre"
            )
            auteurs = [
                a["author"]["display_name"]
                for a in travail.get("authorships", [])
                if a.get("author", {}).get("display_name")
            ]
            auteurs_texte = ", ".join(auteurs[:3])
            if len(auteurs) > 3:
                auteurs_texte += " et al."

            annee = travail.get("publication_year", "?")
            citations = travail.get("cited_by_count", 0)
            type_travail = travail.get("type", "")
            lien = travail.get("doi")
            if not lien:
                lien = (
                    travail.get("primary_location", {}) or {}
                ).get("landing_page_url")
            if not lien:
                lien = travail.get("id", "")

            lignes.append(f"[O{i}] OpenAlex — {titre}")
            if auteurs_texte:
                lignes.append(f"Auteur(s) : {auteurs_texte}")
            lignes.append(f"Année : {annee}")
            lignes.append(f"Citations : {citations}")
            lignes.append(f"Type : {type_travail}")
            resume = reconstruire_resume_openalex(travail)
            if resume:
                lignes.append(f"Résumé : {resume}")
            if lien:
                lignes.append(f"Lien : {lien}")
            lignes.append("")

    if livrable == "synthese":
        if question:
            lignes.extend(
                [
                    "CONSIGNE FINALE :",
                    "Rédige maintenant la synthèse en français et réponds "
                    "directement à la question de recherche.",
                    "N'écris pas une description du dossier : appuie-toi sur "
                    "ces sources comme sur n'importe quelle documentation.",
                    "Termine par la bibliographie avec les liens fournis.",
                ]
            )
        else:
            lignes.extend(
                [
                    "CONSIGNE FINALE :",
                    "Rédige maintenant la synthèse en français en respectant "
                    "les règles ci-dessus.",
                    "Termine par la bibliographie avec les liens fournis.",
                ]
            )
    else:
        nom_livrable = LIVRABLES.get(livrable, "livrable").lower()
        lignes.extend(
            [
                "CONSIGNE FINALE :",
                f"Rédige maintenant le livrable demandé ({nom_livrable}) "
                "en français, en respectant le format et le public indiqués.",
                "N'écris pas une description du dossier : appuie-toi sur "
                "ces sources comme sur n'importe quelle documentation.",
                "Termine par les sources avec les liens fournis.",
            ]
        )

    return "\n".join(lignes)


def construire_prompt_mise_en_forme(sujet, question, livrable, synthese=""):
    """Prépare le prompt qui transforme une synthèse en livrable."""
    nom_livrable = LIVRABLES.get(livrable, "Livrable")
    synthese = (synthese or "").strip()
    lignes = [
        "Tu vas transformer une synthèse historique en un livrable adapté.",
        "",
        f"SUJET : {sujet}",
    ]

    if question:
        lignes.append(f"QUESTION DE RECHERCHE : {question}")

    lignes.extend(
        [
            "",
            f"LIVRABLE DEMANDÉ : {nom_livrable}",
            "",
            "RÈGLES :",
        ]
    )

    if synthese:
        lignes.extend(
            [
                "1. Appuie-toi uniquement sur la synthèse fournie ci-dessous.",
                "2. La synthèse est déjà fournie : ne demande pas de la "
                "coller et ne demande aucune confirmation.",
                "3. Ne rajoute aucune information, aucun chiffre, aucune "
                "source nouvelle.",
                "4. Conserve les citations [W1], [G1], [H1], [O1] et les "
                "nuances.",
                "5. Si une information manque, écris [À compléter] au lieu "
                "de l'inventer.",
                "6. Réécris le texte pour le public visé : ne te contente "
                "pas de le résumer.",
            ]
        )
    else:
        lignes.extend(
            [
                "1. Appuie-toi uniquement sur la synthèse historique que je "
                "viens de te fournir dans cette conversation.",
                "2. Si aucune synthèse n'est présente, réponds seulement : "
                "« Colle d'abord la synthèse historique. »",
                "3. Ne rajoute aucune information, aucun chiffre, aucune "
                "source nouvelle.",
                "4. Conserve les citations [W1], [G1], [H1], [O1] et les "
                "nuances.",
                "5. Si une information manque, écris [À compléter] au lieu "
                "de l'inventer.",
                "6. Réécris le texte pour le public visé : ne te contente "
                "pas de le résumer.",
            ]
        )

    lignes.extend(
        [
            "",
            *instructions_livrable(livrable, question),
        ]
    )

    if synthese:
        lignes.extend(
            [
                "",
                "SYNTHÈSE À TRANSFORMER :",
                "--- DÉBUT DE LA SYNTHÈSE ---",
                synthese,
                "--- FIN DE LA SYNTHÈSE ---",
            ]
        )

    lignes.extend(
        [
            "",
            "CONSIGNE FINALE :",
            f"Rédige maintenant le livrable « {nom_livrable} » en français, "
            "à partir de la synthèse ci-dessus.",
        ]
    )

    return "\n".join(lignes)


def sauvegarder_prompt(sujet, question, wikipedia, gallica, hal, openalex):
    """Enregistre le prompt dans un fichier texte."""
    dossier = Path(__file__).parent / "dossiers"
    dossier.mkdir(exist_ok=True)
    nom_fichier = f"prompt_{slugifier(sujet)}_{date.today().isoformat()}.txt"
    chemin = dossier / nom_fichier
    prompt = construire_prompt(
        sujet, question, wikipedia, gallica, hal, openalex
    )
    chemin.write_text(prompt, encoding="utf-8")
    return chemin


def afficher_resultats(sujet, question=""):
    print(f"\n🔎 Recherche sur : {sujet}\n")
    if question:
        print(f"❓ Question : {question}\n")

    data_wikipedia = afficher_wikipedia(sujet)
    data_gallica = afficher_gallica(sujet)
    data_hal = afficher_hal(sujet)
    data_openalex = afficher_openalex(sujet)

    print("\n" + "=" * 60)
    print("🧠 COMPARAISON")
    print("=" * 60)
    print("Wikipédia : aperçu général, utile pour comprendre le sujet.")
    print("Gallica : documents historiques numérisés, utile pour les sources.")
    print("HAL : travaux académiques français, utile pour approfondir.")
    print("OpenAlex : travaux académiques internationaux récents.")
    print(
        "Pour une recherche fiable, compare les sources et note "
        "les dates, les auteurs et les points de désaccord."
    )

    choix = input(
        "\nVeux-tu sauvegarder ce dossier de recherche ? (o/n) "
    ).strip().lower()
    if choix.startswith("o"):
        chemin = sauvegarder_dossier(
            sujet,
            question,
            data_wikipedia,
            data_gallica,
            data_hal,
            data_openalex,
        )
        print(f"\n✅ Dossier sauvegardé : {chemin}")

    choix_prompt = input(
        "\nVeux-tu générer le prompt pour ChatGPT/Claude ? (o/n) "
    ).strip().lower()
    if choix_prompt.startswith("o"):
        chemin_prompt = sauvegarder_prompt(
            sujet,
            question,
            data_wikipedia,
            data_gallica,
            data_hal,
            data_openalex,
        )
        print(f"\n✅ Prompt sauvegardé : {chemin_prompt}")
        print(
            "Ouvre ce fichier, copie tout son contenu, "
            "puis colle-le dans ChatGPT ou Claude."
        )


if __name__ == "__main__":
    sujet = input("Quel sujet de recherche ? ")
    question = input(
        "Question de recherche (facultatif, Entrée pour passer) ? "
    )
    afficher_resultats(sujet, question)
