# SportTrack — Plateforme de Suivi des Performances Sportives

Application Python (**uv**, **Streamlit**, **Altair**, **ReportLab**, **SQLAlchemy**, **scikit-learn**) dédiée à l'enregistrement, la validation, l'analyse et l'exportation des séances d'entraînement sportif pour trois athlètes fictifs (`Ali`, `Sara`, `Youssef`) sur trois disciplines (`course`, `vélo`, `natation`).

---

## Déploiement en ligne (Cloud)

- **Application en ligne (Streamlit Community Cloud) :** https://sporttrackdasboard.streamlit.app/
- **Base de données (TiDB Cloud — compatible MySQL) :** connectée via SQLAlchemy + PyMySQL (`SPORTTRACK_DATABASE_URL` configuré dans les **Secrets** de Streamlit Cloud, schéma défini dans `data/schema.sql`).
- **Accès démonstration (écran de connexion) :**
  - Identifiant : `admin`
  - Mot de passe : `mypassword`
- **Résilience hors ligne :** en exécution locale sans serveur SQL configuré, l'application bascule automatiquement sur `data/sessions.csv`.

---

## Architecture du projet

```text
SportTrack/
├── app.py                     # Interface Streamlit (Tableau de bord, Séances, Analyse, Rapport)
├── ui_style.py                # Thème sombre athlétique (#0B0F0D / #22C55E), cartes KPI et badges
├── .streamlit/config.toml       # Configuration du thème Streamlit
├── assets/
│   ├── banner.svg             # Bannière SVG originale
│   └── background.jpg         # Image de fond avec superposition sombre
├── src/
│   ├── auth.py                # Authentification admin (PBKDF2-HMAC-SHA256, sans import Streamlit)
│   ├── models.py              # Dataclass Session, ACTIVITIES, UNITS (sans import Streamlit)
│   ├── validation.py          # Validation des entrées (durée > 0, distance >= 0, date ISO, sport)
│   ├── metrics.py             # speed_kmh, cumulative_duration, progress_per_activity
│   ├── weekly.py              # Semaines ISO, comparaison des 2 dernières semaines, objectif hebdo
│   ├── consistency.py         # Règles de cohérence R01-R06 (seuils centralisés par sport)
│   ├── ml_isolation.py        # Détection d'anomalies IsolationForest (baseline OMS, seuil p2)
│   ├── storage.py             # Persistance MySQL (SQLAlchemy) avec fallback automatique CSV local
│   └── report.py              # Génération de rapports PDF individuels (ReportLab + Matplotlib)
├── scripts/
│   ├── generate_sessions.py   # Génère 60 séances réalistes (octobre–décembre 2026)
│   ├── build_normal_baseline.py # Génère 200 séances normales (seed=0) pour l'IsolationForest
│   └── predict_sessions.py    # Prédit les anomalies sur les 60 séances de data/sessions.csv
├── data/
│   ├── sessions.csv           # Jeu de données de démonstration (60 séances)
│   ├── normal_baseline.csv    # Baseline normale (200 séances, sans étiquette)
│   └── schema.sql             # Schéma MySQL (tables users et sessions)
├── models/
│   └── isolation.joblib       # Modèles IsolationForest + seuil (2e percentile) pré-entraînés
├── docs/
│   ├── consistency_rules.md   # Documentation des règles métier R01-R06
│   ├── baseline_rules.md      # Hypothèses OMS 2020 pour la baseline normale
│   └── credits.md             # Crédits graphiques
└── tests/                     # Suite pytest (auth, validation, métriques, hebdo, stockage, ML)
```

---

## Guide de lancement

### 1. Prérequis et installation
```powershell
uv sync
```

### 2. Authentification et lancement (mode local CSV automatique)
L'accès au tableau de bord est protégé par un écran de connexion (`src/auth.py`) configuré via `.env` (`ADMIN_USERNAME` et `ADMIN_PASSWORD` ou `ADMIN_PASSWORD_HASH`, par défaut `admin` / `admin`).

Si aucun serveur MySQL n'est démarré, l'application bascule automatiquement sur le fichier local `data/sessions.csv` :
```powershell
uv run streamlit run app.py
```

### 3. Optionnel — Connexion à MySQL Server
1. Exécuter `data/schema.sql` sur votre serveur MySQL pour créer les tables `users` et `sessions`.
2. Copier `.env.example` vers `.env` et renseigner vos identifiants (`MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE` ou `SPORTTRACK_DATABASE_URL`).
3. Lancer `uv run streamlit run app.py`, puis utiliser **Importer CSV** dans la barre supérieure pour charger `data/sessions.csv` dans MySQL.

### 4. Lancer les tests automatisés (56 tests) et la détection ML
```powershell
uv run python -m pytest -v
uv run python scripts/predict_sessions.py
```

---

## Règles de gestion, résultats et limites

### Règles métier (`src/consistency.py` & `docs/consistency_rules.md`)
- **Séparation stricte des sports :** les vitesses ne sont **jamais** comparées entre `course`, `vélo` et `natation`.
- **Unités internes :** dates au format ISO `YYYY-MM-DD`, durées en minutes (`float`) converties en `H:MM` uniquement à l'affichage.
- **Seuils centralisés :**
  - `R01` Vitesse max : `course > 45 km/h`, `vélo > 60 km/h`, `natation > 10 km/h`
  - `R02` Distance nulle avec durée positive
  - `R03` Durée excessive : `> 600 min`
  - `R04` Durée `<= 0`
  - `R05` Distance `< 0`
  - `R06` Distance max : `course > 100 km`, `vélo > 300 km`, `natation > 20 km`

### Modèle ML (`src/ml_isolation.py` & `docs/baseline_rules.md`)
- Un modèle `IsolationForest` (`n_estimators=200`, `random_state=42`) par sport entraîné sur `data/normal_baseline.csv` (200 séances générées selon les repères hebdomadaires OMS 2020).
- Seuil d'anomalie dérivé au **2e percentile** des `score_samples` de la baseline : **`-0.616264`**.
- **Résultats sur `data/sessions.csv` (60 séances) :** `1 / 60` séance signalée (`Ali | 2026-10-21 | vélo | score=-0.6264`), distribution des scores `min / médiane / max = -0.6264 / -0.4931 / -0.4372`.

### Limites connues
- Les vitesses et distances de `normal_baseline.csv` sont des **hypothèses de modélisation** (l'OMS 2020 ne définit que des durées et intensités hebdomadaires).
- Les données de démonstration sont synthétiques (`Ali`, `Sara`, `Youssef`).

---

## Exportations disponibles (onglet `Rapport`)
- **Rapport PDF individuel** (`src/report.py`) : KPI, comparaison des 2 dernières semaines ISO, objectif hebdomadaire, graphiques Matplotlib séparés par sport, anomalies et journal des séances.
- **Export CSV** (`export_sessions_csv`) : téléchargement des séances filtrées par sportif ou de l'ensemble du jeu de données.

---

## Tableau des tests documentés (Validation)

### Vérification d'un calcul à la main
- **Vitesse moyenne (`speed_kmh`) :** pour une séance de `vélo` de `10.0 km` en `30.0 min` :
  $$\text{vitesse} = \frac{10.0\text{ km}}{30.0 / 60\text{ h}} = \frac{10.0}{0.5} = 20.0\text{ km/h}$$
- **Progression par activité (`progress_per_activity`) :** si la première séance de `course` est à `10.0 km/h` et la dernière à `12.0 km/h` :
  $$\text{progression} = \frac{12.0 - 10.0}{10.0} \times 100 = +20.0\%$$

### Matrice de tests (3 cas normaux, 3 cas limites, 2 cas d'erreur + scénario de validation)

| ID | Catégorie | Entrée | Résultat attendu | Résultat obtenu | Statut |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **T1** | Normal | `Session("Sara", "2026-10-12", "vélo", 30.0, 10.0)` | `speed_kmh` = `20.0` km/h | `20.0` km/h | Passé (`test_metrics.py`) |
| **T2** | Normal | 2 séances `course` (`10 km/h` → `12 km/h`) + 1 `vélo` (`30 km/h`) | `progress_per_activity("course")` = `+20.0%` (ignore `vélo`) | `20.0` | Passé (`test_metrics.py`) |
| **T3** | Normal | `Sara` : `150 min` en `2026-W52`, objectif `180 min` | `done=150`, `remaining=30`, `achieved=False` | Conforme | Passé (`test_weekly.py`) |
| **T4** | Limite (Scénario) | `Session("Ali", "2026-10-10", "course", 0.0, 5.0)` | `speed_kmh` retourne `None` sans planter | `None` | Passé (`test_metrics.py`) |
| **T5** | Limite (Scénario) | Séances en `W41` et `W44` uniquement (`weekly_series_with_gaps`) | `W42` et `W43` présents avec `0.0` min | `0.0` min | Passé (`test_weekly.py`) |
| **T6** | Limite (Scénario) | Modification de `duration_min` (`30` → `45` min) | `cumulative_duration` passe de `90.0` à `105.0` min | `105.0` min | Passé (`test_metrics.py` & `test_weekly.py`) |
| **T7** | Erreur | `validate_session` avec `duration_min = 0` ou `-5` | Lève `ValueError` (`duration_min`) | `ValueError` levée | Passé (`test_validation.py`) |
| **T8** | Erreur | `validate_session` avec `activity = "tennis"` ou `distance_km = -1` | Lève `ValueError` | `ValueError` levée | Passé (`test_validation.py`) |
