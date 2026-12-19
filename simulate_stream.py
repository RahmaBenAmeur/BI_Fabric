import argparse, json, os, time
from datetime import datetime, timezone
import pandas as pd

# Colonnes NON envoyées : un capteur ne sait pas qu'il est en panne
EXCLURE = ["is_failure", "failure_id", "Unnamed: 0"]

parser = argparse.ArgumentParser()
parser.add_argument("--fichier", default="data/metropt_sample.csv")
parser.add_argument("--vitesse", type=float, default=20, help="lignes envoyées par seconde (1 ligne = 10 s de données)")
parser.add_argument("--debut", help="heure des données où commencer, ex. '2020-07-15 14:10'")
parser.add_argument("--fin", help="heure des données où s'arrêter (exclue)")
parser.add_argument("--historique-heures", type=float, default=0,
                    help="avant --debut, envoyer d'un coup ces heures de données (la détection regarde 30 min en arrière)")
parser.add_argument("--local", action="store_true", help="test sans Fabric : écrit les événements dans --sortie")
parser.add_argument("--sortie", default="data/test_stream.jsonl")
args = parser.parse_args()

df = pd.read_csv(args.fichier)
df = df.rename(columns={"timestamp": "OriginalTimestamp"})
df = df.drop(columns=[c for c in EXCLURE if c in df.columns])

# Choix de la période : --debut / --fin portent sur l'heure des données, pas sur l'heure d'envoi
heure = pd.to_datetime(df["OriginalTimestamp"])
garder = pd.Series(True, index=df.index)
if args.debut:
    garder &= heure >= pd.Timestamp(args.debut) - pd.Timedelta(hours=args.historique_heures)
if args.fin:
    garder &= heure < pd.Timestamp(args.fin)
avant = (heure < pd.Timestamp(args.debut)) if args.debut else pd.Series(False, index=df.index)
historique, direct = df[garder & avant], df[garder & ~avant]
print(f"{len(historique)} événements d'historique, puis {len(direct)} à {args.vitesse} lignes/s")

def evenements(lignes):
    envoi = datetime.now(timezone.utc).isoformat()   # heure d'envoi réelle
    for e in lignes.to_dict("records"):
        e = {k: (None if pd.isna(v) else v) for k, v in e.items()}
        e["EventTime"] = envoi
        yield json.dumps(e)

if args.local:
    with open(args.sortie, "w", encoding="utf-8") as f:
        for lignes in (historique, direct):
            for e in evenements(lignes):
                f.write(e + "\n")
    print(f"Test local OK : voir {args.sortie}")
else:
    try:
        from dotenv import load_dotenv
        load_dotenv()                         # lit EVENTSTREAM_CONN dans .env s'il existe
    except ImportError:
        pass
    from azure.eventhub import EventHubProducerClient, EventData
    conn = os.environ["EVENTSTREAM_CONN"]     # chaîne de connexion de l'Eventstream
    producer = EventHubProducerClient.from_connection_string(conn)

    def envoyer(lignes):
        lot = producer.create_batch()
        for e in evenements(lignes):
            try:
                lot.add(EventData(e))
            except ValueError:                # lot plein (1 Mo) : on l'envoie et on continue
                producer.send_batch(lot)
                lot = producer.create_batch()
                lot.add(EventData(e))
        if len(lot):
            producer.send_batch(lot)

    taille = max(1, int(args.vitesse))        # un lot par seconde (une ligne à la fois sous 1 ligne/s)
    try:
        with producer:
            if len(historique):
                envoyer(historique)
                print(f"Historique envoyé : {len(historique)} événements avant {args.debut}")
            depart = time.monotonic()
            for i in range(0, len(direct), taille):
                envoyer(direct.iloc[i:i + taille])
                fait = min(i + taille, len(direct))
                print(f"{fait}/{len(direct)} envoyés, données à {direct['OriginalTimestamp'].iloc[fait - 1]}", end="\r")
                time.sleep(max(0, depart + fait / args.vitesse - time.monotonic()))
        print("\nTerminé")
    except KeyboardInterrupt:
        print("\nArrêté")
