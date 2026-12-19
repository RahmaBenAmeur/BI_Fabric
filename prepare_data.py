import pandas as pd
import numpy as np
from pathlib import Path

# ------------------------- PARAMÈTRES -------------------------
FICHIER_ENTREE = Path("data/MetroPT3(AirCompressor).csv")
FICHIER_SORTIE = Path("data/metropt_clean.csv")
FICHIER_RAPPORT = Path("data/rapport_qualite.txt")
COLONNE_DATE = "timestamp"
LIMITE_INTERPOLATION = 30

# Périodes de panne (fuites d'air) des rapports de maintenance : Veloso et al.,
# « The MetroPT dataset for predictive maintenance », Scientific Data 9, 764 (2022)
PANNES = [
    (1, "2020-04-18 00:00:00", "2020-04-18 23:59:59"),
    (2, "2020-05-29 23:30:00", "2020-05-30 06:00:00"),
    (3, "2020-06-05 10:00:00", "2020-06-07 14:30:00"),
    (4, "2020-07-15 14:30:00", "2020-07-15 19:00:00"),
]
# ---------------------------------------------------------------

rapport = []
def log(msg):
    print(msg)
    rapport.append(str(msg))

# 1. Lecture en texte pour détecter les formats incohérents
df = pd.read_csv(FICHIER_ENTREE, dtype=str)
df.columns = df.columns.str.strip()
log(f"Lignes lues : {len(df)}")
log(f"Colonnes : {list(df.columns)}")

df = df.apply(lambda s: s.str.strip())
df = df.replace({"": np.nan, "NaN": np.nan, "nan": np.nan, "NULL": np.nan,
                 "null": np.nan, "None": np.nan, "-": np.nan})

# 2. Dates : conversion de format (la valeur de la date n'est pas modifiée)
df[COLONNE_DATE] = pd.to_datetime(df[COLONNE_DATE], errors="coerce")
invalides = df[COLONNE_DATE].isna().sum()
log(f"Dates invalides : {invalides}")
df = df.dropna(subset=[COLONNE_DATE])   # impossible de savoir si elles étaient en panne

# 3. Colonnes numériques
autres = [c for c in df.columns if c != COLONNE_DATE]
for c in autres:
    df[c] = pd.to_numeric(df[c], errors="coerce")

df = df.sort_values(COLONNE_DATE).reset_index(drop=True)

# 4. Marquage des périodes de panne (ajout de 2 colonnes, rien n'est supprimé)
df["is_failure"] = 0
df["failure_id"] = 0
for fid, debut, fin in PANNES:
    masque = (df[COLONNE_DATE] >= debut) & (df[COLONNE_DATE] <= fin)
    df.loc[masque, "is_failure"] = 1
    df.loc[masque, "failure_id"] = fid
    log(f"Panne {fid} : {masque.sum()} lignes protégées ({debut} → {fin})")

protege = df[df["is_failure"] == 1].copy()
normal = df[df["is_failure"] == 0].copy()

# 5. Rapport sur les périodes protégées (on constate, on ne corrige pas)
log("\nPériodes de panne (non modifiées) :")
log(f"  Valeurs manquantes : {int(protege[autres].isna().sum().sum())}")
log(f"  Doublons d'horodatage : {int(protege.duplicated(subset=[COLONNE_DATE]).sum())}")

# 6. Nettoyage du reste des données uniquement
n = len(normal)
normal = normal.drop_duplicates()
normal = normal.drop_duplicates(subset=[COLONNE_DATE], keep="first")
log(f"\nDoublons supprimés (hors pannes) : {n - len(normal)}")

colonnes_flag = ["is_failure", "failure_id"]
binaires = [c for c in autres
            if set(df[c].dropna().unique()).issubset({0, 1, 0.0, 1.0})]
mesures = [c for c in autres if c not in binaires]
log(f"Colonnes binaires : {binaires}")
log(f"Colonnes de mesure : {mesures}")

manq = normal[autres].isna().sum()
log("Valeurs manquantes (hors pannes) :")
log(manq[manq > 0] if manq.sum() > 0 else "Aucune")

normal = normal.set_index(COLONNE_DATE)
normal[mesures] = normal[mesures].interpolate(method="time",
                                              limit=LIMITE_INTERPOLATION,
                                              limit_direction="both")
normal[binaires] = normal[binaires].ffill(limit=LIMITE_INTERPOLATION) \
                                   .bfill(limit=LIMITE_INTERPOLATION)
normal = normal.reset_index()

n = len(normal)
normal = normal.dropna(subset=autres)
log(f"Lignes supprimées (trous trop longs, hors pannes) : {n - len(normal)}")

# 7. Recomposition : périodes normales nettoyées + périodes de panne intactes
df = pd.concat([normal, protege]).sort_values(COLONNE_DATE).reset_index(drop=True)

for c in binaires:
    if df[c].notna().all():
        df[c] = df[c].astype(int)

# 8. Contrôle final
for fid, _, _ in PANNES:
    avant = int((protege["failure_id"] == fid).sum())
    apres = int((df["failure_id"] == fid).sum())
    log(f"Contrôle panne {fid} : {avant} lignes avant, {apres} après "
        f"{'OK' if avant == apres else 'ERREUR'}")

ecarts = df[COLONNE_DATE].diff().dropna()
log(f"\nPas de temps habituel : {ecarts.median()}")
log(f"Période : {df[COLONNE_DATE].min()} → {df[COLONNE_DATE].max()}")
log(f"Lignes finales : {len(df)}")
log(f"\nTypes :\n{df.dtypes}")

df.to_csv(FICHIER_SORTIE, index=False, date_format="%Y-%m-%d %H:%M:%S")
FICHIER_RAPPORT.write_text("\n".join(rapport), encoding="utf-8")