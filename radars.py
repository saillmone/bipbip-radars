#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Rassemble les radars fixes de France dans radars.json.

Lufop (ODbL) est la source principale. La liste officielle du ministère de l'Intérieur
(data.gouv.fr, Licence Ouverte 2.0) et OpenStreetMap (ODbL) la contrôlent et la complètent.
La base est refaite entièrement à chaque fois. Au moindre doute, rien n'est écrit.

    CLE_LUFOP=... python3 radars.py            fabrique la base
    python3 radars.py --donnees sources.json   même chose, sans réseau, sur des sources enregistrées
"""
import argparse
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

import lufop

JEU = "https://www.data.gouv.fr/api/1/datasets/6712583387af110196942793/"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
REQUETE = """[out:json][timeout:300];
area["ISO3166-1"="FR"][admin_level=2]->.f;
(node["highway"="speed_camera"](area.f);rel["type"="enforcement"](area.f);)->.a;
.a out body;
node(r.a);out skel;"""
AGENT = {"User-Agent": "radars-fixes-france/2.0"}
FORMAT = 1
MINIMUM = {"officiels": 2500, "osm": 1000}
METROPOLE = (41.2, 51.2, -5.3, 9.7)
PAIRE_M, LOIN_M, MEME_LIEU_M, MEME_APPAREIL_M = 150, 400, 60, 15
CHANTIER_MAX_J = 730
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


def distance_r(a, b):
    return distance((a["lat"], a["lon"]), (b["lat"], b["lon"]))


def en_metropole(r):
    return METROPOLE[0] < r["lat"] < METROPOLE[1] and METROPOLE[2] < r["lon"] < METROPOLE[3]


class Grille:
    """Retrouve vite les radars proches d'un point."""
    PAS = 0.01

    def __init__(self, radars=()):
        self.cases = defaultdict(list)
        for r in radars:
            self.cases[self.case(r)].append(r)

    def case(self, r):
        return math.floor(r["lat"] / self.PAS), math.floor(r["lon"] / self.PAS)

    def proches(self, r, limite):
        """[(distance, radar)] du plus proche au plus loin."""
        n = 1 + int(limite / 700)
        a, o = self.case(r)
        l = [(distance_r(r, x), x["id"], x) for i in range(-n, n + 1) for j in range(-n, n + 1) for x in self.cases.get((a + i, o + j), ())]
        return [(d, x) for d, _, x in sorted(l, key=lambda t: t[:2]) if d < limite]


# ------------------------------------------------------------------- Lufop
def categorie(nom):
    """Le numéro de type varie selon les documents de Lufop ; le nom, lui, est stable."""
    n = nom.lower()
    for mot, c in (("chantier", "chantier"), ("feu rouge", "feu rouge"), ("passage", "passage à niveau"), ("covoiturage", "ignoré"),
                   ("poid", "ignoré"), ("troncon debut", "tronçon"), ("troncon fin", "fin de tronçon"), ("radar fixe", "vitesse")):
        if mot in n:
            return c
    return None


def lire_lufop(bruts, jour):
    """(radars, noms inconnus). Une fiche illisible compte comme inconnue."""
    types = {"tourelle": "tourelle", "discriminant": "discriminant", "urbain": "urbain", "ancienne": "fixe"}
    res, inconnus = [], Counter()
    for r in bruts:
        if r.get("pays") != "FR":
            continue
        c = categorie(r.get("name") or "")
        try:
            lat, lon = float(r["lat"]), float(r["lng"])
        except (KeyError, TypeError, ValueError):
            c = None
        if c is None:
            inconnus[(r.get("name") or "").strip()] += 1
            continue
        x = {"id": f"L{r['ID']}", "cat": c, "type": types.get(r.get("typeradar")) if c == "vitesse" else c, "vma": vitesse(str(r.get("vitesse") or "")),
             "lat": lat, "lon": lon, "caps": [], "maj": str(r.get("update") or "")[:10]}
        if c == "ignoré" or not en_metropole(x):
            continue
        if c == "chantier" and (not x["maj"] or (jour - datetime.date.fromisoformat(x["maj"])).days > CHANTIER_MAX_J):
            continue
        try:
            cap = float(r.get("azimut")) % 360
            x["caps"] = [cap, (cap + 180) % 360] if r.get("flash") == "D" else [cap]
        except (TypeError, ValueError):
            pass
        res.append(x)
    return res, inconnus


# -------------------------------------------------------------- croisement
def genre(r):
    return "feu" if r["type"] in ("feu rouge", "passage à niveau") else "vitesse"


def paires(a, b, limite, convient):
    """Associations un à un, les plus proches d'abord : {position dans a: position dans b}."""
    g = Grille(dict(x, _j=j) for j, x in enumerate(b))
    l = sorted((d, i, x["_j"]) for i, r in enumerate(a) for d, x in g.proches(r, limite) if convient(r, x, d))
    pris_a, pris_b, res = set(), set(), {}
    for _, i, j in l:
        if i not in pris_a and j not in pris_b:
            pris_a.add(i)
            pris_b.add(j)
            res[i] = j
    return res


def croiser(lufop_, off, osm_):
    """Rend la base et le compte de chaque décision."""
    bilan = Counter()
    chantiers = [r for r in lufop_ if r["cat"] == "chantier"]
    fixes = [dict(r) for r in lufop_ if r["cat"] != "chantier"]
    off, osm_ = [r for r in off if en_metropole(r)], [r for r in osm_ if en_metropole(r)]
    g_osm = Grille(osm_)

    def ajouter_sens(r, caps):
        neufs = [c for c in caps if all(ecart(c, k) > 120 for k in r["caps"])]
        if neufs and r["caps"]:
            r["caps"] += neufs[:1]
            r["confirmer"] = "sens"
        return bool(neufs)

    def completer(r, o):
        if r["cat"] == "vitesse" and o["type"] and genre(o) == "vitesse" and (r["type"] is None or (r["type"] == "fixe" and o["type"] == "discriminant")):
            r["type"] = o["type"]
        if genre(r) == "vitesse" and genre(o) == "feu":
            r["feu"] = True
        elif genre(r) == "feu" and genre(o) == "vitesse" and o["vma"]:
            r["type"], r["feu"] = o["type"], True
        r["vma"] = r["vma"] or o["vma"]

    # Les fins de tronçon participent : la liste officielle place souvent son point à la sortie.
    p = paires(off, fixes, PAIRE_M, lambda o, r, d: genre(o) == genre(r) or d < MEME_APPAREIL_M)
    for i, j in p.items():
        completer(fixes[j], off[i])
    bilan["officiels retrouvés"] = len(p)
    g_fixes, pris, restants = Grille(fixes), {fixes[j]["id"] for j in p.values()}, []
    for i, o in enumerate(off):
        if i in p:
            continue
        # Deuxième fiche officielle pour le même appareil.
        meme = next((r for _, r in g_fixes.proches(o, MEME_LIEU_M) if genre(r) == genre(o)), None)
        if meme:
            bilan["fiches officielles en double"] += 1
            ajouter_sens(meme, [c for _, x in g_osm.proches(o, MEME_LIEU_M) if genre(x) == genre(o) for c in x["caps"]])
        else:
            restants.append(o)
    libres = [r for r in fixes if r["id"] not in pris]

    def osm_sur_place(o, r):
        l = [x for _, x in g_osm.proches(o, MEME_LIEU_M) if genre(x) == genre(o)]
        return any(distance_r(x, o) < distance_r(x, r) for x in l)
    # Un tronçon officiel près d'une entrée ou d'une sortie connue, à la même vitesse : c'est le même, même si OSM le voit aussi.
    bornes = Grille(r for r in fixes if r["cat"] in ("tronçon", "fin de tronçon"))
    n = len(restants)
    restants = [o for o in restants if o["type"] != "tronçon" or not any(r["vma"] == o["vma"] for _, r in bornes.proches(o, LOIN_M))]
    bilan["tronçons officiels déjà connus"] = n - len(restants)
    p = paires(restants, libres, LOIN_M, lambda o, r, d: genre(o) == genre(r) == "vitesse" and (o["type"] == "discriminant" or o["vma"] == r["vma"]) and not osm_sur_place(o, r))
    for i, j in p.items():
        completer(libres[j], restants[i])
    bilan["officiels retrouvés plus loin"] = len(p)
    seuls = []
    for i, o in enumerate(restants):
        if i in p:
            continue
        l = [x for _, x in g_osm.proches(o, 100) if genre(x) == genre(o)]
        r = dict(o, cat=o["type"] if genre(o) == "feu" else "vitesse", maj="")
        if l:
            r["caps"] = list(next((x["caps"] for x in l if x["caps"]), []))
            r["vma"] = next((x["vma"] for x in l if x["vma"]), r["vma"]) if o["type"] == "discriminant" else r["vma"]
        else:
            r["confirmer"] = "radar"
        # La liste officielle répète parfois le même radar, au même endroit et dans le même sens.
        if any(genre(x) == genre(r) and distance_r(x, r) < MEME_LIEU_M and (not x["caps"] or not r["caps"] or any(ecart(a, b) < 45 for a in x["caps"] for b in r["caps"])) for x in seuls):
            bilan["fiches officielles répétées"] += 1
            continue
        bilan["officiels seuls, vus par OSM" if l else "officiels seuls, à confirmer"] += 1
        seuls.append(r)
    fixes = [r for r in fixes if r["cat"] != "fin de tronçon"]
    for r in fixes:
        proches = [c for _, x in g_osm.proches(r, MEME_LIEU_M) if genre(x) == genre(r) for c in x["caps"]]
        if not r["caps"] and proches:
            r["caps"] = proches[:1]
            bilan["sens venu d'OSM"] += 1
        elif r["caps"] and proches and all(ecart(c, k) > 120 for c in proches for k in r["caps"]):
            ajouter_sens(r, proches)
            bilan["sens opposés"] += 1
        r["type"] = r["type"] or "fixe"
    bilan["chantiers"] = len(chantiers)
    return fixes + seuls + chantiers, bilan


# ---------------------------------------------------- reprises et contrôles
def lire_base(chemin):
    if not Path(chemin).exists():
        return []
    return json.loads(Path(chemin).read_text(encoding="utf-8"))["radars"]


def est_lufop(r):
    return r["id"].startswith("L")


def reprendre(lufop_, ancienne, echecs):
    """Une zone en échec garde les radars Lufop de l'ancienne base. Une donnée fraîche l'emporte toujours.

    `repris` compte les semaines de reprise. Seuls ces radars-là le portent : les autres lignes ne changent pas.
    """
    vus = {r["id"] for r in lufop_}
    repris = [dict(r, cat=categorie_base(r), caps=[float(c) for c in r.get("caps", [])], vma=r.get("vma"), maj=r.get("maj", ""), repris=r.get("repris", 0) + 1)
              for r in ancienne if est_lufop(r) and r["id"] not in vus and any(z.contient(r["lat"], r["lon"]) for z in echecs)]
    return lufop_ + [r for r in repris if r["repris"] <= 4]


def categorie_base(r):
    return r["type"] if r["type"] in ("chantier", "feu rouge", "passage à niveau", "tronçon", "fin de tronçon") else "vitesse"


def controler(base, lus, ancienne, echecs, nb_zones, inconnus, nb_fiches, bilan, nb_off):
    """Raisons de ne pas publier. Une liste vide : tout va bien.

    [lus] : radars de Lufop avant croisement. Après, les autres sources cacheraient une panne de Lufop.
    """
    raisons = []

    def dire(condition, texte):
        if condition:
            raisons.append(texte)
    dire(len(echecs) > 0.10 * nb_zones, f"{len(echecs)} zones en échec sur {nb_zones}")
    dire(sum(inconnus.values()) > 0.01 * max(1, nb_fiches), f"noms inconnus chez Lufop : {dict(inconnus.most_common(5))}")
    fixes = [r for r in base if r["cat"] != "chantier"]
    lus = [r for r in lus if r["cat"] != "chantier"]
    vit = [r for r in lus if r["cat"] == "vitesse"]
    dire(len(lus) < 2500, f"seulement {len(lus)} radars fixes chez Lufop")
    dire(sum(bool(r["caps"]) for r in lus) < 0.95 * len(lus), "trop de radars sans sens")
    dire(sum(bool(r["vma"]) for r in vit) < 0.95 * len(vit), "trop de radars de vitesse sans vitesse")
    dire(bilan["officiels retrouvés"] + bilan["officiels retrouvés plus loin"] + bilan["fiches officielles en double"] < 0.85 * nb_off, "trop peu de radars officiels retrouvés")
    avant = [dict(r, cat=categorie_base(r)) for r in ancienne if r["type"] != "chantier" and en_metropole(r)]
    if any(est_lufop(r) for r in avant):        # comparaison possible seulement entre deux bases de même origine
        dire(len(fixes) < 0.9 * len(avant), f"{len(avant)} radars fixes la dernière fois, {len(fixes)} maintenant")
        n, m = Counter(r["cat"] for r in fixes), Counter(r["cat"] for r in avant)
        for c in m:
            dire(m[c] - n[c] > max(10, 0.2 * m[c]), f"catégorie {c} : {m[c]} la dernière fois, {n[c]} maintenant")
        # Par carré d'environ 100 km : une réponse partielle ne se voit pas dans le total.
        def carre(r):
            return math.floor(r["lat"]), math.floor(r["lon"] / 1.4)
        n, m = Counter(map(carre, fixes)), Counter(map(carre, avant))
        for c in m:
            dire(m[c] - n[c] > max(5, 0.3 * m[c]), f"autour de {c[0] + .5:.1f}, {(c[1] + .5) * 1.4:.1f} : {m[c]} la dernière fois, {n[c]} maintenant")
    return raisons


# --------------------------------------------------------------- programme
def ecrire(base, fins, titre, bilan, sortie, jour):
    sortie = Path(sortie)
    texte = mettre_en_forme(base)
    (sortie / "radars.json").write_bytes(texte.encode())
    # Les sorties de tronçon ne sont pas annoncées, mais il les faut pour reprendre une zone en échec la semaine suivante.
    (sortie / "fins-de-troncon.json").write_bytes(mettre_en_forme(fins).encode())
    # La date change chaque semaine : elle garde aussi la tâche GitHub active (arrêt après 60 jours sans activité).
    (sortie / "etat.json").write_text(json.dumps({
        "format": FORMAT, "verifie_le": jour.isoformat(), "radars": len(base), "liste_officielle": titre, "bilan": dict(bilan),
        "octets": len(texte.encode()), "sha256": hashlib.sha256(texte.encode()).hexdigest(),
        "sources": "Lufop.net (ODbL 1.0), ministère de l'Intérieur (Licence Ouverte 2.0), contributeurs OpenStreetMap (ODbL 1.0)",
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def mettre_en_forme(radars):
    lignes = []
    for r in sorted(radars, key=lambda r: (r["id"][0], int(r["id"][1:]) if r["id"][1:].isdigit() else 0, r["id"])):
        o = {"id": r["id"], "type": r["type"], "vma": r["vma"], "lat": round(r["lat"], 5), "lon": round(r["lon"], 5),
             "caps": sorted({round(c) % 360 for c in r["caps"]}), "feu": r.get("feu"), "confirmer": r.get("confirmer"), "maj": r["maj"] or None, "repris": r.get("repris")}
        lignes.append(json.dumps({k: v for k, v in o.items() if v not in (None, [], False)}, ensure_ascii=False, separators=(",", ":")))
    texte = '{"format":%d,"radars":[\n%s\n]}\n' % (FORMAT, ",\n".join(lignes))
    json.loads(texte)
    return texte


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--donnees", help="sources enregistrées, pour refaire la base sans réseau")
    p.add_argument("--sortie", default=".")
    p.add_argument("--si-besoin", action="store_true", help="ne fait rien si la base a été refaite depuis moins de 3 jours")
    a = p.parse_args()
    jour = datetime.date.today()
    if a.si_besoin and Path("etat.json").exists():
        etat = json.loads(Path("etat.json").read_text(encoding="utf-8"))
        vu = datetime.date.fromisoformat(etat["verifie_le"])
        # Une base faite sans Lufop, par l'ancien programme, est toujours à refaire.
        if (jour - vu).days < 3 and "Lufop" in etat.get("sources", ""):
            print(f"Base déjà refaite le {vu:%d/%m/%Y}, rien à faire.")
            return
    if a.donnees:
        d = json.loads(Path(a.donnees).read_text(encoding="utf-8"))
        off, autres, bruts, titre, echecs, nb_zones = d["officiels"], d["osm"], d["lufop"], d["titre"], [], 1
    else:
        print("Liste officielle ...")
        off, ignores, titre = officiels()
        print(f"  {len(off)} radars, {ignores} sans position, fichier {titre}")
        print("OpenStreetMap ...")
        autres = osm()
        print(f"  {len(autres)} radars")
        for nom, n in (("officiels", len(off)), ("osm", len(autres))):
            if n < MINIMUM[nom]:
                sys.exit(f"Source douteuse : {n} radars {nom}. Rien n'a été changé.")
        print("Lufop ...")
        fiches, echecs, nb_zones = lufop.collecter([(r["lat"], r["lon"]) for r in off + autres if en_metropole(r)])
        bruts = list(fiches.values())
    ancienne = lire_base("radars.json")
    lus, inconnus = lire_lufop(bruts, jour)
    tous = reprendre(lus, ancienne + lire_base("fins-de-troncon.json"), echecs)
    base, bilan = croiser(tous, off, autres)
    print(f"Total : {len(base)} radars. " + ", ".join(f"{k} {v}" for k, v in bilan.items()))
    print("  " + ", ".join(f"{t} {n}" for t, n in Counter(r["type"] for r in base).most_common()))
    raisons = controler(base, lus, ancienne, echecs, nb_zones, inconnus, len(bruts), bilan, sum(map(en_metropole, off)))
    if raisons:
        sys.exit("Base refusée, l'ancienne reste en place :\n  " + "\n  ".join(raisons))
    ecrire(base, [r for r in tous if r["cat"] == "fin de tronçon"], titre, bilan, a.sortie, jour)


if __name__ == "__main__":
    main()
