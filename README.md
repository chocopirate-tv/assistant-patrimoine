
# Assistant Patrimoine — version bêta 0.2.2

Adresse publique : <https://assistant-patrimoine.streamlit.app>

Outil de recherche documentaire pour les associations de patrimoine et
d'histoire locale. Il interroge des sources gratuites, affiche les
références, prépare un dossier et génère un prompt à coller dans ChatGPT
ou Claude pour obtenir une synthèse citée.

**Statut : version bêta destinée à des tests externes encadrés.**
Les textes générés doivent être relus avant toute publication.

---

## 1. Ce que fait l'application

- Recherche sur **Wikipédia**, **Gallica** (BnF), **HAL** et **OpenAlex**.
- Affiche les résultats source par source.
- Prépare un **dossier de recherche** téléchargeable.
- Génère un **prompt de synthèse** avec des citations `[W1]`, `[G1]`,
  `[H1]`, `[O1]`.
- Propose cinq livrables : synthèse historique, panneaux d'exposition,
  livret de visite, dossier de subvention, article de bulletin.
- Fonctionne sans API payante : la synthèse est réalisée dans ChatGPT ou
  Claude par copier-coller.

---

## 2. Lancer l'application sur ton ordinateur

### Windows

Double-clique sur :

```text
Lancer l'application web.bat
```

Le navigateur s'ouvre sur `http://localhost:8501`.

### Ligne de commande

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

---

## 3. Déployer pour des tests externes (gratuit)

La méthode la plus simple est **Streamlit Community Cloud**.
Elle donne une adresse web publique que tes testeurs peuvent ouvrir
depuis leur navigateur, sans installer Python.

### Étape 1 — Créer un compte GitHub

1. Va sur <https://github.com>.
2. Crée un compte gratuit.
3. Crée un nouveau dépôt, par exemple `assistant-patrimoine`.
   - Il peut être **public** (le plus simple) ou privé.
   - Ne coche pas l'option « Add a README » si tu importes les fichiers
     depuis ton ordinateur.

### Étape 2 — Envoyer les fichiers

Les fichiers nécessaires au déploiement sont :

```text
app.py
recherche_patrimoine.py
requirements.txt
packages.txt
.streamlit/config.toml
```

Ne pas envoyer :

```text
__pycache__/
dossiers/
*.pyc
```

Le fichier `.gitignore` les exclut automatiquement.

Tu peux envoyer les fichiers avec GitHub Desktop, ou en ligne de commande :

```powershell
git init
git add app.py recherche_patrimoine.py requirements.txt packages.txt .streamlit/config.toml .gitignore
git commit -m "Version beta 0.2.0"
git branch -M main
git remote add origin https://github.com/TON-COMPTE/assistant-patrimoine.git
git push -u origin main
```

### Étape 3 — Déployer sur Streamlit Community Cloud

1. Va sur <https://share.streamlit.io>.
2. Clique sur **Sign in with GitHub** et autorise Streamlit.
3. Clique sur **Create app** (ou **New app**).
4. Choisis :
   - **Repository** : `TON-COMPTE/assistant-patrimoine`
   - **Branch** : `main`
   - **Main file path** : `app.py`
5. Clique sur **Deploy**.
6. Attends la fin de l'installation (quelques minutes).
7. Streamlit affiche une adresse du type :
   `https://assistant-patrimoine.streamlit.app`

Cette adresse est celle que tu partages à tes testeurs.

### Étape 4 — Mettre à jour l'application

Après une modification :

```powershell
git add .
git commit -m "Description de la modification"
git push
```

Streamlit Cloud détecte le changement et redéploie automatiquement.

### En cas de problème

- Ouvre **Manage app** > **Logs** dans Streamlit Cloud.
- Vérifie que `requirements.txt` et `packages.txt` sont bien présents.
- Gallica est interrogé par l'API officielle de la BnF
  (`openapi.bnf.fr`), limitée à 10 recherches par minute.
- Si Gallica répond « réessaie dans une minute », ce quota est atteint.
- Si Wikipédia ou OpenAlex répond « 429 », réessaie dans quelques minutes :
  les quotas gratuits sont partagés.

---

## 4. Tests externes : protocole suggéré

Donne à chaque testeur :

1. L'adresse de l'application.
2. Un sujet et une question, par exemple :
   - Sujet : `abbaye de Cluny`
   - Question : `Quel rôle a joué l'abbaye dans la réforme monastique ?`
3. Trois tâches :
   - lancer la recherche ;
   - ouvrir chaque onglet de sources ;
   - choisir un livrable et copier le prompt.
4. Quatre questions de retour :
   - La recherche a-t-elle abouti ?
   - Les sources affichées sont-elles compréhensibles ?
   - Le prompt est-il facile à copier ?
   - Le livrable obtenu dans ChatGPT est-il utilisable ?

Note les blocages, les messages d'erreur et le temps de réponse.

---

## 5. Limites connues

- **Sources gratuites** : disponibilité variable, quotas et protections
  anti-robot.
- **Gallica** : les documents sont signalés, mais leur texte intégral
  n'est pas lu par l'outil. Quota BnF : 10 recherches par minute.
- **Mise en veille** : sur Streamlit Community Cloud, l'application
  s'endort après 12 heures sans visite. Le premier visiteur clique sur
  « Yes, get this app back up! » et attend environ une minute.
- **HAL et OpenAlex** : seules les notices et les résumés sont exploités.
- **Synthèse** : réalisée par un assistant externe (ChatGPT ou Claude),
  puis relue par un humain.
- **Pas d'authentification** : toute personne ayant le lien peut utiliser
  l'application. Pour une version commerciale, ajouter un accès protégé.
- **Pas de base de données** : les recherches restent dans la session du
  navigateur et ne sont pas conservées côté serveur.

---

## 6. Données personnelles et responsabilité

- L'application ne demande aucun compte et ne collecte aucune donnée
  personnelle.
- Les requêtes sont envoyées aux API publiques de Wikipédia, Gallica,
  HAL et OpenAlex.
- L'hébergeur (Streamlit Community Cloud) peut enregistrer des données
  techniques de connexion. Consulte sa politique de confidentialité.
- Les synthèses générées peuvent contenir des erreurs : une relecture
  humaine est obligatoire avant publication.

---

## 7. Structure du projet

```text
app.py                     Interface Streamlit
recherche_patrimoine.py    Recherche, dossier et prompts
requirements.txt           Dépendances Python
packages.txt               Paquets système (curl)
.streamlit/config.toml     Thème de l'application
dossiers/                  Dossiers générés en local (non versionné)
```

---

## 8. Prochaines étapes envisagées

- Export du livrable final en Markdown ou PDF.
- Recherche de documents et d'images pour les légendes d'exposition.
- Ajout de sources patrimoniales (Mérimée/POP, archives départementales).
- Accès protégé par mot de passe pour les testeurs.
- Historique des recherches.
- Offre commerciale : diagnostic, abonnement, accompagnement.
