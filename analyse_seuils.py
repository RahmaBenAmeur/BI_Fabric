import pandas as pd

df = pd.read_csv("data/metropt_sample.csv", parse_dates=["timestamp"])
capteurs = ["TP2", "TP3", "H1", "DV_pressure", "Reservoirs", "Oil_temperature", "Motor_current"]

pd.set_option("display.width", 200)
for c in capteurs:
    print(f"\n=== {c} ===")
    print(df.groupby("is_failure")[c].describe(percentiles=[0.01, 0.05, 0.5, 0.95, 0.99]).round(2))

# Moyenne horaire pour voir la dérive avant/pendant la panne
horaire = df.set_index("timestamp")[capteurs + ["is_failure"]].resample("1h").mean().round(2)
horaire.to_csv("data/moyennes_horaires.csv")
print("\nMoyennes horaires sauvegardées dans data/moyennes_horaires.csv")

# Temps en charge : le compresseur est « en charge » quand Motor_current > 5 A.
# C'est le signe le plus net d'une fuite : il ne s'arrête presque plus de remplir les réservoirs.
# Part en charge des 30 dernières minutes (même mesure que l'alerte dans Fabric, seuil 90 %)
s = df.set_index("timestamp").sort_index()
charge = (s["Motor_current"] > 5).astype(float).rolling("30min").mean() * 100
print("\n=== Temps en charge sur 30 min (%) ===")
print(charge.groupby(s["is_failure"]).describe(percentiles=[0.05, 0.5, 0.95]).round(1))
print(f"Part du temps au-dessus de 90 % : hors panne {(charge[s.is_failure == 0] >= 90).mean():.1%}, "
      f"pendant la panne {(charge[s.is_failure == 1] >= 90).mean():.1%}")
