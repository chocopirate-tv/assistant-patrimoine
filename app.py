from datetime import date

import streamlit as st

from recherche_patrimoine import (
    LIVRABLES,
    chercher_gallica,
    chercher_hal,
    chercher_openalex,
    chercher_wikipedia,
    construire_dossier,
    construire_prompt,
    construire_prompt_mise_en_forme,
    lire_wikipedia,
    nettoyer_texte,
    reconstruire_resume_openalex,
    slugifier,
)

st.set_page_config(
    page_title="Assistant Patrimoine",
    page_icon="🏛️",
    layout="wide",
)

VERSION = "0.2.2-bêta"
CONTACT_EMAIL = "dehorssebastien@outlook.fr"  # Adresse de signalement (bêta).


@st.cache_data(ttl=3600, show_spinner=False)
def wikipedia_cached(sujet):
    return chercher_wikipedia(sujet)


@st.cache_data(ttl=3600, show_spinner=False)
def lire_wikipedia_cached(titre):
    return lire_wikipedia(titre)


@st.cache_data(ttl=3600, show_spinner=False)
def gallica_cached(sujet):
    return chercher_gallica(sujet)


@st.cache_data(ttl=3600, show_spinner=False)
def hal_cached(sujet):
    return chercher_hal(sujet)


@st.cache_data(ttl=3600, show_spinner=False)
def openalex_cached(sujet):
    return chercher_openalex(sujet)

st.title("🏛️ Assistant de recherche pour le patrimoine")
st.caption(
    "Un outil pour les associations, les musées et les passionnés d'histoire."
)

with st.sidebar:
    st.header("Comment ça marche")
    st.markdown(
        """
        1. Entre un sujet et, si tu veux, une question de recherche.
        2. Le programme interroge **Wikipédia**, **Gallica**, **HAL** et **OpenAlex**.
        3. Il affiche les sources et prépare un dossier.
        4. Il génère un prompt à coller dans ChatGPT ou Claude.
        """
    )
    st.divider()
    st.caption(f"Version {VERSION} — sources gratuites.")
    with st.expander("Limites de la version bêta"):
        st.markdown(
            """
            - Les sources gratuites peuvent être temporairement
              indisponibles (limites de débit).
            - Les documents Gallica sont signalés, mais ne sont pas lus
              intégralement.
            - Les textes générés doivent être relus avant publication.
            - Aucune donnée personnelle n'est collectée.
            """
        )
    if st.button(
        "Réinitialiser la recherche",
        key="reset",
        use_container_width=True,
    ):
        st.session_state.resultats = None
        st.rerun()

with st.form("formulaire_recherche"):
    sujet = st.text_input(
        "Sujet de recherche",
        placeholder="Ex. : civilisation égyptienne",
        key="sujet",
    )

    question = st.text_input(
        "Question de recherche (facultatif)",
        placeholder=(
            "Ex. : Quel rôle a joué le Nil dans l'éclosion "
            "de la civilisation égyptienne ?"
        ),
        key="question",
    )

    col1, col2 = st.columns([1, 3])
    with col1:
        lancer = st.form_submit_button(
            "Rechercher",
            type="primary",
            use_container_width=True,
        )
    with col2:
        st.caption(
            "Appuie sur Entrée ou clique sur le bouton. "
            "La recherche peut prendre quelques secondes."
        )

if "resultats" not in st.session_state:
    st.session_state.resultats = None

if lancer:
    if not sujet.strip():
        st.warning("Écris un sujet de recherche.")
    elif len(sujet.strip()) > 120:
        st.warning(
            "Le sujet est trop long. Utilise un lieu, un monument ou un "
            "thème en quelques mots."
        )
    elif len(question.strip()) > 300:
        st.warning(
            "La question est trop longue. Reformule-la en une phrase."
        )
    else:
        data = {
            "sujet": sujet.strip(),
            "question": question.strip(),
            "wikipedia": None,
            "wikipedia_message": "",
            "gallica": None,
            "gallica_message": "",
            "hal": None,
            "hal_message": "",
            "openalex": None,
            "openalex_message": "",
        }

        with st.spinner("Recherche sur Wikipédia..."):
            try:
                resultats_wikipedia = wikipedia_cached(data["sujet"])
                if resultats_wikipedia:
                    premier_titre = resultats_wikipedia[0]["title"]
                    resume, texte = lire_wikipedia_cached(premier_titre)
                    data["wikipedia"] = {
                        "resultats": resultats_wikipedia,
                        "premier_titre": premier_titre,
                        "resume": resume,
                        "texte": texte,
                    }
                else:
                    data["wikipedia_message"] = "Aucun résultat Wikipédia."
            except Exception as erreur:
                data["wikipedia_message"] = f"Erreur Wikipédia : {erreur}"

        with st.spinner("Recherche sur Gallica..."):
            try:
                data["gallica"] = gallica_cached(data["sujet"])
            except Exception as erreur:
                data["gallica_message"] = f"Erreur Gallica : {erreur}"

        with st.spinner("Recherche sur HAL..."):
            try:
                data["hal"] = hal_cached(data["sujet"])
            except Exception as erreur:
                data["hal_message"] = f"Erreur HAL : {erreur}"

        with st.spinner("Recherche sur OpenAlex..."):
            try:
                data["openalex"] = openalex_cached(data["sujet"])
            except RuntimeError as erreur:
                data["openalex_message"] = str(erreur)
            except Exception as erreur:
                data["openalex_message"] = f"Erreur OpenAlex : {erreur}"

        st.session_state.resultats = data
        st.rerun()

if st.session_state.resultats:
    data = st.session_state.resultats
    st.subheader(f"Résultats pour : {data['sujet']}")
    if data.get("question"):
        st.caption(f"❓ {data['question']}")

    if not any(
        [
            data.get("wikipedia"),
            data.get("gallica"),
            data.get("hal"),
            data.get("openalex"),
        ]
    ):
        st.warning(
            "Aucune source n'a répondu. Les services sont peut-être "
            "momentanément indisponibles. Réessaie dans quelques minutes."
        )

    st.caption(
        "👉 Ton dossier est dans le premier onglet « 🧠 Synthèse & dossier ». "
        "Les sources trouvées sont dans les onglets suivants "
        "(sur téléphone, fais glisser les onglets vers la gauche)."
    )

    onglets = st.tabs(
        [
            "🧠 Synthèse & dossier",
            "📖 Wikipédia",
            "📚 Gallica",
            "🎓 HAL",
            "🌍 OpenAlex",
        ]
    )

    with onglets[1]:
        if data["wikipedia"]:
            st.markdown(f"### {data['wikipedia']['premier_titre']}")
            st.write(data["wikipedia"]["resume"])

            autres = data["wikipedia"]["resultats"][1:]
            if autres:
                st.markdown("#### Autres résultats")
                for resultat in autres:
                    titre = resultat["title"]
                    lien = (
                        "https://fr.wikipedia.org/wiki/"
                        + titre.replace(" ", "_")
                    )
                    extrait = nettoyer_texte(resultat["snippet"])
                    st.markdown(f"**[{titre}]({lien})**")
                    st.caption(extrait)
        else:
            st.info(
                data["wikipedia_message"] or "Aucun résultat Wikipédia."
            )

    with onglets[2]:
        if data["gallica"]:
            for resultat in data["gallica"]:
                st.markdown(f"#### {resultat['titre']}")
                if resultat["createur"]:
                    st.write(f"**Auteur :** {resultat['createur']}")
                if resultat["date"]:
                    st.write(f"**Date :** {resultat['date']}")
                if resultat["types"]:
                    st.write(f"**Type :** {', '.join(resultat['types'])}")
                if resultat["description"]:
                    st.write(f"**Description :** {resultat['description']}")
                if resultat["lien"]:
                    st.markdown(f"[Voir sur Gallica]({resultat['lien']})")
                st.divider()
        else:
            st.info(
                data["gallica_message"] or "Aucun document Gallica."
            )

    with onglets[3]:
        if data["hal"]:
            for travail in data["hal"]:
                st.markdown(f"#### {travail['titre']}")
                if travail["auteurs"]:
                    auteurs = travail["auteurs"]
                    if len(auteurs) > 3:
                        auteurs_texte = ", ".join(auteurs[:3]) + " et al."
                    else:
                        auteurs_texte = ", ".join(auteurs)
                    st.write(f"**Auteur(s) :** {auteurs_texte}")
                st.write(
                    f"**Année :** {travail['annee']}  \n"
                    f"**Type :** {travail['type']}"
                )
                if travail["resume"]:
                    st.write(travail["resume"])
                if travail["lien"]:
                    st.markdown(f"[Voir sur HAL]({travail['lien']})")
                st.divider()
        else:
            st.info(
                data["hal_message"] or "Aucun travail académique sur HAL."
            )

    with onglets[4]:
        if data["openalex"]:
            for travail in data["openalex"]:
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

                st.markdown(f"#### {titre}")
                if auteurs_texte:
                    st.write(f"**Auteur(s) :** {auteurs_texte}")
                st.write(
                    f"**Année :** {travail.get('publication_year', '?')}  \n"
                    f"**Citations :** {travail.get('cited_by_count', 0)}  \n"
                    f"**Type :** {travail.get('type', '')}"
                )

                resume = reconstruire_resume_openalex(travail)
                if resume:
                    st.write(resume)

                lien = travail.get("doi")
                if not lien:
                    lien = (
                        travail.get("primary_location", {}) or {}
                    ).get("landing_page_url")
                if not lien:
                    lien = travail.get("id", "")
                if lien:
                    st.markdown(f"[Voir la source]({lien})")

                st.divider()
        else:
            st.info(
                data["openalex_message"] or "Aucun travail académique."
            )

    with onglets[0]:
        st.markdown("### Version gratuite : ton livrable dans ChatGPT ou Claude")

        livrable = st.selectbox(
            "1. Choisis le type de livrable",
            options=list(LIVRABLES),
            format_func=lambda cle: LIVRABLES[cle],
            key="livrable",
            help=(
                "La synthèse historique est le document de base. Les autres "
                "formats adaptent le ton et la structure pour ta structure."
            ),
        )
        st.caption(f"Livrable choisi : **{LIVRABLES[livrable]}**")

        if livrable == "synthese":
            st.markdown(
                "**2. Copie le prompt ci-dessous**, ouvre ChatGPT, colle-le "
                "et envoie-le."
            )
        else:
            st.markdown(
                "**2. Copie le prompt de transformation ci-dessous** et "
                "colle-le dans la conversation ChatGPT qui contient déjà ta "
                "synthèse.\n\n"
                "**Pas encore de synthèse ?** Ouvre l'encadré « Tu n'as pas "
                "encore de synthèse ? » plus bas pour obtenir le prompt de "
                "recherche."
            )

        with st.expander("Aide et pièges à éviter"):
            st.markdown(
                "📱 **Sur téléphone** : utilise l'icône de copie du bloc. "
                "Si elle ne fonctionne pas, ouvre le fichier `.txt` "
                "téléchargé, sélectionne tout, copie, puis colle le texte "
                "dans la zone de message — sans le joindre.\n\n"
                "⚠️ **Ne joins pas le fichier `.md`** à ChatGPT : colle bien "
                "le texte du prompt. Le fichier `.md` sert seulement à "
                "archiver les sources, et ChatGPT se contenterait de le "
                "résumer.\n\n"
                "💡 Si ChatGPT répond « j'ai bien reçu le document » et te "
                "pose une question au lieu de rédiger, réponds-lui : "
                "« Rédige le livrable demandé maintenant. »"
            )

        nom_base = f"{slugifier(data['sujet'])}_{date.today().isoformat()}"

        if livrable == "synthese":
            prompt = construire_prompt(
                data["sujet"],
                data.get("question", ""),
                data["wikipedia"],
                data["gallica"],
                data["hal"],
                data["openalex"],
                livrable="synthese",
            )
            st.code(
                prompt,
                language="markdown",
                wrap_lines=True,
                height=420,
            )
            st.link_button(
                "Ouvrir ChatGPT dans un nouvel onglet", "https://chatgpt.com/"
            )
            st.download_button(
                "Télécharger le prompt (.txt)",
                prompt,
                file_name=f"prompt_{nom_base}.txt",
                mime="text/plain",
                use_container_width=True,
            )
        else:
            st.markdown(
                f"#### Prompt de transformation — {LIVRABLES[livrable]}"
            )

            with st.expander(
                "Option : inclure la synthèse dans le prompt (si tu ouvres "
                "une nouvelle conversation)"
            ):
                synthese_collee = st.text_area(
                    "Colle ici la synthèse rédigée par ChatGPT",
                    placeholder=(
                        "Elle sera ajoutée au prompt : ChatGPT n'aura pas "
                        "besoin de la conversation précédente."
                    ),
                    height=180,
                    key="synthese_collee",
                )

            if synthese_collee.strip():
                st.caption(
                    "La synthèse est incluse : ce prompt fonctionne dans "
                    "une nouvelle conversation."
                )
            else:
                st.caption(
                    "À coller dans la conversation ChatGPT qui contient déjà "
                    "la synthèse historique."
                )

            prompt_mise_en_forme = construire_prompt_mise_en_forme(
                data["sujet"],
                data.get("question", ""),
                livrable,
                synthese=synthese_collee,
            )
            st.code(
                prompt_mise_en_forme,
                language="markdown",
                wrap_lines=True,
                height=320,
            )
            st.download_button(
                "Télécharger le prompt de transformation (.txt)",
                prompt_mise_en_forme,
                file_name=f"prompt_{livrable}_{nom_base}.txt",
                mime="text/plain",
                use_container_width=True,
            )

            with st.expander(
                "Tu n'as pas encore de synthèse ? Prompt de recherche (étape 1)"
            ):
                st.caption(
                    "Colle ce prompt dans une nouvelle conversation ChatGPT. "
                    "Il produit la synthèse historique, puis reviens au prompt "
                    "de transformation ci-dessus."
                )
                prompt = construire_prompt(
                    data["sujet"],
                    data.get("question", ""),
                    data["wikipedia"],
                    data["gallica"],
                    data["hal"],
                    data["openalex"],
                    livrable="synthese",
                )
                st.code(
                    prompt,
                    language="markdown",
                    wrap_lines=True,
                    height=360,
                )
                st.link_button(
                    "Ouvrir ChatGPT dans un nouvel onglet",
                    "https://chatgpt.com/",
                )
                st.download_button(
                    "Télécharger le prompt de recherche (.txt)",
                    prompt,
                    file_name=f"prompt_recherche_{nom_base}.txt",
                    mime="text/plain",
                    use_container_width=True,
                )

        dossier = construire_dossier(
            data["sujet"],
            data.get("question", ""),
            data["wikipedia"],
            data["gallica"],
            data["hal"],
            data["openalex"],
        )
        with st.expander("Archiver le dossier de recherche (.md)"):
            st.caption(
                "Pour tes archives uniquement. Ne le joins pas à ChatGPT : "
                "colle le prompt ci-dessus."
            )
            st.download_button(
                "Télécharger le dossier de recherche (.md)",
                dossier,
                file_name=f"dossier_{nom_base}.md",
                mime="text/markdown",
                use_container_width=True,
            )

        st.info(
            "Ton abonnement ChatGPT (ou Claude) suffit : colle les prompts "
            "ci-dessus dans la conversation. L'application n'utilise "
            "aucune API payante."
        )

st.divider()
st.caption(
    f"Assistant Patrimoine — version {VERSION}. "
    "Sources : Wikipédia, Gallica, HAL, OpenAlex. "
    "Les textes générés doivent être vérifiés avant publication. "
    "Aucune donnée personnelle n'est collectée."
)
if CONTACT_EMAIL:
    st.link_button(
        "Signaler un problème",
        f"mailto:{CONTACT_EMAIL}?subject=Assistant%20Patrimoine%20-%20signalement",
    )

MENTIONS_LEGALES = f"""
#### Éditeur

**Sébastien Dehors**, entrepreneur individuel — marque **CADAVREX CORPORATION**  
19 avenue Henri Rochereau, 85110 Chantonnay, France  
SIREN : 753 216 621  
Contact : {CONTACT_EMAIL}  
Directeur de la publication : Sébastien Dehors

#### Hébergeur

L'application est hébergée par **Snowflake Inc.** (service Streamlit Community Cloud),  
Suite 3A, 106 East Babcock Street, Bozeman, MT 59715, États-Unis.  
Contact : legal@streamlit.io

#### Sources et licences

- **Wikipédia** : les résumés affichés proviennent de Wikipédia en français et sont
  diffusés sous licence
  [Creative Commons Attribution – Partage dans les mêmes conditions (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/deed.fr).
  Les auteurs sont les contributeurs de chaque article, dont l'historique est
  consultable sur Wikipédia. Toute réutilisation de ces textes doit respecter
  cette licence.
- **Gallica** (Bibliothèque nationale de France) : métadonnées obtenues par
  l'API officielle de la BnF, placées sous Licence Ouverte. Les documents
  restent consultables sur gallica.bnf.fr, selon les conditions d'utilisation
  de Gallica.
- **HAL** (CCSD) et **OpenAlex** (OurResearch) : notices et résumés
  d'articles scientifiques ; chaque article reste la propriété de ses auteurs
  et de ses éditeurs.

L'Assistant Patrimoine n'est ni affilié à ces organismes ni approuvé par eux.

#### Données personnelles

- L'application ne demande aucun compte et n'enregistre aucune donnée
  personnelle. Les recherches restent dans la session de ton navigateur.
- Les mots de ta recherche sont transmis aux services publics interrogés
  (Wikipédia, Gallica, HAL, OpenAlex) : n'y mets aucune information
  personnelle.
- L'hébergeur peut enregistrer des données techniques de connexion (adresse IP,
  navigateur) : voir la politique de confidentialité de Snowflake.
- Si tu écris via le bouton « Signaler un problème », ton adresse e-mail et ton
  message servent uniquement à te répondre.
- Pour toute question ou demande sur tes données : {CONTACT_EMAIL}.
  Tu peux aussi saisir la CNIL (cnil.fr).

#### Responsabilité

Cet outil est en version bêta. Les résultats dépendent de sources externes et
peuvent être incomplets ou erronés. Les textes produits avec l'aide d'une IA
doivent être relus et vérifiés avant toute publication.
"""

with st.expander("Mentions légales, sources et données personnelles"):
    st.markdown(MENTIONS_LEGALES)
