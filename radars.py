#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rassemble les radars fixes de France dans radars.json.

Sources : liste officielle du ministère de l'Intérieur (data.gouv.fr, Licence Ouverte 2.0)
et OpenStreetMap (ODbL), qui apporte surtout le sens de contrôle et des radars en plus.
Sans dépendance. En cas de doute sur une source, le programme s'arrête sans rien écrire.
"""
import csv
import datetime
import hashlib
import io
import json
import math
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

JEU = "https://www.data.gouv.fr/api/1/datasets/6712583387af110196942793/"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
REQUETE = """[out:json][timeout:300];
area["ISO3166-1"="FR"][admin_level=2]->.f;
(node["highway"="speed_camera"](area.f);rel["type"="enforcement"](area.f);)->.a;
.a out body;
node(r.a);out skel;"""
AGENT = {"User-Agent": "radars-fixes-france/1.0"}
FORMAT = 1
FUSION_M = 150          # radar officiel et radar OSM considérés comme le même
BAISSE_MAX = 0.8        # une source qui perd plus de 20 % de ses radars est jugée douteuse
MINIMUM = {"officiels": 2500, "osm": 1000}
TYPES = {"ETF": "fixe", "ETD": "discriminant", "ETT": "tourelle", "ETU": "urbain",
         "ETVM": "tronçon", "ETFR": "feu rouge", "ETPN": "passage à niveau"}


def telecharger(url, donnees=None, essais=3, attente=20):
    for n in range(essais):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, donnees, AGENT), timeout=400) as r:
                return r.read()
        except OSError as e:
            print(f"  {urllib.parse.urlparse(url).netloc} : {e}")
            if n < essais - 1:
                time.sleep(attente * (n + 1))
    raise OSError(f"pas de réponse de {urllib.parse.urlparse(url).netloc}")


def distance(a, b):
    x = (b[1] - a[1]) * 111320 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(x, (b[0] - a[0]) * 111320)


def azimut(a, b):
    x = (b[1] - a[1]) * 111320 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.degrees(math.atan2(x, (b[0] - a[0]) * 111320)) % 360


def ecart(a, b):
    return abs((a - b + 180) % 360 - 180)


def vitesse(t):
    m = re.fullmatch(r"\s*(\d{2,3})(\s*km/h)?\s*", t or "")
    return int(m.group(1)) if m and 20 <= int(m.group(1)) <= 130 else None


# ---------------------------------------------------------------- officiel
def officiels():
    """La liste change de fichier chaque année : on prend le CSV le plus récent du jeu de données."""
    fichiers = [r for r in json.loads(telecharger(JEU))["resources"] if (r.get("format") or "").lower() == "csv"]
    f = max(fichiers, key=lambda r: r["last_modified"])
    brut = telecharger(f["url"])
    try:
        texte = brut.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = brut.decode("cp1252")
    lignes = csv.DictReader(io.StringIO(texte), delimiter=max(";,\t", key=texte.split("\n", 1)[0].count))

    def colonne(mot):
        def simple(t):
            return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")
        return next(c for c in lignes.fieldnames if mot in simple(c))
    c_id, c_type, c_vma, c_lat, c_lon = map(colonne, ("numero", "type", "vma", "latitude", "longitude"))
    radars, ignores = [], 0
    for li in lignes:
        try:
            lat, lon = (float(li[c].replace(",", ".")) for c in (c_lat, c_lon))
        except (ValueError, AttributeError):
            ignores += 1
            continue
        code = (li[c_type] or "").strip().upper()
        radars.append({"id": "F" + li[c_id].strip(), "type": TYPES.get(code, code.lower() or None), "vma": vitesse(li[c_vma]),
                       "lat": lat, "lon": lon, "caps": []})
    return radars, ignores, f["title"]


# --------------------------------------------------------------------- OSM
def osm():
    donnees = urllib.parse.urlencode({"data": REQUETE}).encode()
    for k, serveur in enumerate(OVERPASS):
        try:
            elements = json.loads(telecharger(serveur, donnees))
            break
        except (OSError, ValueError):
            if k == len(OVERPASS) - 1:
                raise
    if "error" in (elements.get("remark") or "").lower():
        raise ValueError(elements["remark"])
    noeuds = {e["id"]: e for e in elements["elements"] if e["type"] == "node" and "lat" in e}
    cameras = {i: e["tags"] for i, e in ((e["id"], e) for e in elements["elements"] if e["type"] == "node")
               if e.get("tags", {}).get("highway") == "speed_camera"}
    infos = defaultdict(list)
    for r in elements["elements"]:
        tags = r.get("tags", {})
        if r["type"] != "relation" or tags.get("enforcement") not in ("maxspeed", "average_speed", "traffic_signals"):
            continue
        roles = defaultdict(list)
        for m in r["members"]:
            if m["type"] == "node" and m["ref"] in noeuds:
                roles[m["role"]].append((m["ref"], (noeuds[m["ref"]]["lat"], noeuds[m["ref"]]["lon"])))
        de, vers = roles["from"], roles["to"] or roles["device"]
        cap = azimut(de[0][1], vers[0][1]) if de and vers and distance(de[0][1], vers[0][1]) > 5 else None
        type_ = {"average_speed": "tronçon", "traffic_signals": "feu rouge"}.get(tags["enforcement"])
        for ref, _ in roles["device"]:
            infos[ref].append((cap, vitesse(tags.get("maxspeed")), type_))
    res = []
    for ref in sorted(set(infos) | set(cameras)):
        i, e = infos.get(ref, []), noeuds[ref]
        res.append({"id": f"O{ref}", "type": next((x[2] for x in i if x[2]), "fixe"),
                    "vma": next((x[1] for x in i if x[1]), None) or vitesse(cameras.get(ref, {}).get("maxspeed")),
                    "lat": e["lat"], "lon": e["lon"], "caps": [x[0] for x in i if x[0] is not None]})
    return res


def absorber(garde, autre):
    for cap in autre["caps"]:
        if all(ecart(cap, c) > 60 for c in garde["caps"]):
            garde["caps"].append(cap)
    if garde["type"] == "discriminant":     # la liste officielle donne souvent la limite des poids lourds
        garde["vma"] = max(garde["vma"] or 0, autre["vma"] or 0) or None
    garde["vma"] = garde["vma"] or autre["vma"]


def fusionner(off, osm_):
    """La liste officielle prime ; OSM apporte les sens et les radars en plus."""
    cases = defaultdict(list)

    def proche(r, limite, voulu):
        la, lo = math.floor(r["lat"] * 100), math.floor(r["lon"] * 100)
        l = [(distance((a["lat"], a["lon"]), (r["lat"], r["lon"])), a["id"], a) for i in (-1, 0, 1) for j in (-1, 0, 1)
             for a in cases[la + i, lo + j] if a["id"][0] == voulu]
        return min(l)[2] if l and min(l)[0] < limite else None

    def ranger(r):
        cases[math.floor(r["lat"] * 100), math.floor(r["lon"] * 100)].append(r)
    for r in off:
        ranger(r)
    tous = list(off)
    for b in osm_:
        a = proche(b, FUSION_M, "F") or proche(b, 50, "O")
        if a:
            absorber(a, b)
        else:
            ranger(b)
            tous.append(b)
    return tous


def main():
    print("Liste officielle ...")
    off, ignores, titre = officiels()
    print(f"  {len(off)} radars, {ignores} sans position, fichier {titre}")
    print("OpenStreetMap ...")
    autres = osm()
    print(f"  {len(autres)} radars, dont {sum(bool(r['caps']) for r in autres)} avec un sens")
    fichier, fiche = Path("radars.json"), Path("etat.json")
    avant = json.loads(fiche.read_text(encoding="utf-8")) if fiche.exists() else {}
    for nom, n in (("officiels", len(off)), ("osm", len(autres))):
        plancher = max(MINIMUM[nom], avant.get(nom, 0) * BAISSE_MAX)
        if n < plancher:
            sys.exit(f"Source douteuse : {n} radars {nom}, au moins {plancher:.0f} attendus. Rien n'a été changé.")
    tous = fusionner(off, autres)
    print(f"Total : {len(tous)} radars, dont {sum(bool(r['caps']) for r in tous)} avec un sens")
    print("  " + ", ".join(f"{t} {n}" for t, n in Counter(r["type"] for r in tous).most_common()))
    lignes = []
    for r in sorted(tous, key=lambda r: r["id"]):
        o = {"id": r["id"], "type": r["type"], "vma": r["vma"], "lat": round(r["lat"], 5), "lon": round(r["lon"], 5),
             "caps": sorted(round(c) % 360 for c in r["caps"])}
        lignes.append(json.dumps({k: v for k, v in o.items() if v not in (None, [])}, ensure_ascii=False, separators=(",", ":")))
    texte = '{"format":%d,"radars":[\n%s\n]}\n' % (FORMAT, ",\n".join(lignes))
    json.loads(texte)
    fichier.write_bytes(texte.encode())
    # La date change chaque semaine : elle garde aussi la tâche GitHub active (arrêt après 60 jours sans activité).
    fiche.write_text(json.dumps({
        "format": FORMAT, "verifie_le": datetime.date.today().isoformat(), "radars": len(tous), "officiels": len(off), "osm": len(autres),
        "liste_officielle": titre, "octets": len(texte.encode()), "sha256": hashlib.sha256(texte.encode()).hexdigest(),
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
