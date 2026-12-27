# -*- coding: utf-8 -*-
"""Lecture des radars fixes de Lufop par son API officielle (données ODbL 1.0).

La clé vient de la variable CLE_LUFOP. Elle figure dans l'adresse des requêtes :
rien n'est affiché sans passer par masquer().
"""
import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request

ADRESSE = "https://api.lufop.net/api"
BUDGET = 180                # requêtes par jour ; l'offre gratuite en permet 200
PAUSE_S = 6.5               # 10 requêtes par minute au plus
PLEIN = 200                 # une réponse de cette taille est tronquée
ZONE_KM = 50                # demi-côté d'une zone ; l'API compte en centaines de mètres


class Zone:
    def __init__(self, lat, lon, demi_km):
        self.lat, self.lon, self.demi = lat, lon, demi_km
        self.dlat = demi_km / 111.32
        self.dlon = self.dlat / math.cos(math.radians(lat))

    def contient(self, lat, lon):
        return abs(lat - self.lat) <= self.dlat and abs(lon - self.lon) <= self.dlon

    def couper(self):
        """Quatre zones qui se recouvrent un peu."""
        return [Zone(self.lat + i * self.dlat / 2, self.lon + j * self.dlon / 2, self.demi * 0.53) for i in (-1, 1) for j in (-1, 1)]


def zones(points):
    """Rectangles couvrant tous les points connus, sans la mer ni l'étranger. Recouvrement de 5 %."""
    res, lat = [], 41.3
    while lat < 51.6:
        z = Zone(lat, 0, ZONE_KM)
        lon = -5.4
        while lon < 10.2:
            c = Zone(lat, lon, ZONE_KM)
            if any(c.contient(*p) for p in points):
                res.append(c)
            lon += z.dlon * 1.9
        lat += z.dlat * 1.9
    return res


def masquer(texte, cle):
    for forme in {cle, urllib.parse.quote(cle), urllib.parse.quote(cle, safe=""), urllib.parse.quote_plus(cle)} - {""}:
        texte = texte.replace(forme, "***")
    return texte


def interroger(cle, zone):
    """Liste brute des radars, ou None en cas d'échec.

    L'API répond `null`, et non `[]`, quand elle ne trouve rien. Toute autre réponse qu'une liste est un échec.
    """
    p = urllib.parse.urlencode({"key": cle, "format": "json", "pays": "fr", "nbr": PLEIN, "q": f"{zone.lat:.4f},{zone.lon:.4f}",
                                "m": math.ceil(zone.demi * 10)}, safe=",")
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{ADRESSE}?{p}", headers={"User-Agent": "radars-fixes-france/2.0"}), timeout=90) as r:
            o = json.loads(r.read())
    except (OSError, ValueError) as e:
        print("  " + masquer(f"{type(e).__name__} {e}", cle)[:120])
        return None
    if o is None:
        return []
    return o if isinstance(o, list) and all(isinstance(x, dict) and "ID" in x for x in o) else None


def collecter(points, cle=None, lire=interroger, pause=PAUSE_S):
    """(radars bruts par identifiant, zones en échec, nombre de zones). [points] : radars déjà connus des autres sources."""
    cle = cle or os.environ["CLE_LUFOP"].strip()
    a_faire = [(z, 0) for z in zones(points)]
    total, radars, echecs, requetes = len(a_faire), {}, [], 0
    while a_faire:
        z, essais = a_faire.pop(0)
        if requetes >= BUDGET:
            echecs.append(z)
            continue
        debut = time.monotonic()
        l = lire(cle, z)
        requetes += 1
        connus = sum(z.contient(*p) for p in points)
        # Une zone vide alors que les autres sources y voient plusieurs radars n'est pas crédible.
        if l is None or (not l and connus >= 3):
            if essais < 2:
                a_faire.append((z, essais + 1))     # en fin de file : le serveur a le temps de se reprendre
            else:
                echecs.append(z)
        elif len(l) >= PLEIN:                       # taille brute, avant tout filtre
            if z.demi < 2:
                echecs.append(z)
            else:
                a_faire += [(q, 0) for q in z.couper()]
                total += 3
        else:
            radars.update((str(r["ID"]), r) for r in l)
        if a_faire:
            time.sleep(max(0.0, pause - (time.monotonic() - debut)))
    print(f"  {requetes} requêtes, {total} zones, {len(echecs)} en échec, {len(radars)} fiches")
    return radars, echecs, total
