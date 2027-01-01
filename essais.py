# -*- coding: utf-8 -*-
"""Essais des règles, sans réseau : python3 essais.py"""
import datetime
import unittest

import lufop
import radars as R

JOUR = datetime.date(2027, 1, 4)
M = 1 / 111320          # un mètre vers le nord


def off(n, y=0.0, type_="fixe", vma=80):
    return {"id": f"F{n}", "type": type_, "vma": vma, "lat": 48 + y * M, "lon": 0.0, "caps": []}


def osm(n, y=0.0, caps=(), type_="fixe", vma=None):
    return {"id": f"O{n}", "type": type_, "vma": vma, "lat": 48 + y * M, "lon": 0.0, "caps": list(caps)}


def fiche(n, y=0.0, nom="Radar Fixe FR 80", vitesse="80", azimut="0", flash="F", type_="ancienne", pays="FR", maj="2026-12-01 10:00:00"):
    return {"ID": str(n), "name": nom, "lat": 48 + y * M, "lng": 0.0, "vitesse": vitesse, "azimut": azimut, "flash": flash, "typeradar": type_, "pays": pays, "update": maj}


def croiser(fiches, offs=(), osms=()):
    base, bilan = R.croiser(R.lire_lufop(fiches, JOUR)[0], list(offs), list(osms))
    return {r["id"]: r for r in base}, bilan


class Croisement(unittest.TestCase):
    def test_paire_simple(self):
        b, _ = croiser([fiche(1, vitesse="110", type_="discriminant")], [off(1, 50, "discriminant", 80)])
        self.assertEqual(list(b), ["L1"])
        self.assertEqual((b["L1"]["vma"], b["L1"]["type"], b["L1"]["caps"]), (110, "discriminant", [0]))

    def test_les_plus_proches_d_abord(self):
        _, bilan = croiser([fiche(1, 0), fiche(2, 100)], [off(1, 90), off(2, 10)])
        self.assertEqual(bilan["officiels retrouvés"], 2)

    def test_fiche_officielle_en_double(self):
        b, bilan = croiser([fiche(1)], [off(1, 5, "tourelle"), off(2, 20, "tourelle")], [osm(1, 20, [180])])
        self.assertEqual(list(b), ["L1"])
        self.assertEqual(bilan["fiches officielles en double"], 1)
        self.assertEqual((sorted(b["L1"]["caps"]), b["L1"]["confirmer"]), ([0, 180], "sens"))

    def test_vitesse_et_feu(self):
        b, _ = croiser([fiche(1, nom="Radar Feu Rouge FR", vitesse="")], [off(1, 5, "tourelle", 50)])
        self.assertEqual((b["L1"]["type"], b["L1"]["feu"], b["L1"]["vma"]), ("tourelle", True, 50))
        b, _ = croiser([fiche(1, nom="Radar Feu Rouge FR", vitesse="")], [off(1, 5, "tourelle", None)])
        self.assertEqual(b["L1"]["type"], "feu rouge")
        b, _ = croiser([fiche(1, nom="Radar Feu Rouge FR", vitesse="")], [off(1, 40, "tourelle", 50)])
        self.assertEqual(set(b), {"L1", "F1"})

    def test_chantier_n_absorbe_pas_un_fixe(self):
        b, _ = croiser([fiche(1, nom="Radar Chantier FR ")], [off(1, 5)])
        self.assertEqual(set(b), {"L1", "F1"})

    def test_chantier_trop_vieux(self):
        # 24 mois au plus.
        self.assertEqual(set(croiser([fiche(1, nom="Radar de Chantier FR", maj="2025-12-01 00:00:00")])[0]), {"L1"})
        self.assertEqual(croiser([fiche(1, nom="Radar de Chantier FR", maj="2024-12-01 00:00:00")])[0], {})

    def test_fin_de_troncon(self):
        fin = [fiche(1, nom="FR Radar Troncon Debut FR"), fiche(2, 3000, nom="Radar Troncon Fin FR")]
        b, _ = croiser(fin, [off(1, 3010, "tronçon")])
        self.assertEqual(list(b), ["L1"])

    def test_troncon_officiel_isole(self):
        deb = fiche(1, nom="FR Radar Troncon Debut FR", vitesse="80")
        self.assertEqual(set(croiser([deb], [off(1, 300, "tronçon")], [osm(1, 300, [0])])[0]), {"L1"})
        self.assertEqual(set(croiser([deb], [off(1, 5000, "tronçon")], [osm(1, 5000, [0])])[0]), {"L1", "F1"})

    def test_second_passage(self):
        self.assertEqual(set(croiser([fiche(1)], [off(1, 300)])[0]), {"L1"})
        self.assertEqual(set(croiser([fiche(1)], [off(1, 500)])[0]), {"L1", "F1"})
        self.assertEqual(set(croiser([fiche(1)], [off(1, 300, vma=50)])[0]), {"L1", "F1"})
        self.assertEqual(set(croiser([fiche(1)], [off(1, 300)], [osm(1, 310, [0])])[0]), {"L1", "F1"})
        feux = croiser([fiche(1, nom="Radar Feu Rouge FR", vitesse="")], [off(1, 200, "feu rouge", None)])[0]
        self.assertEqual(set(feux), {"L1", "F1"})

    def test_officiel_seul(self):
        b, _ = croiser([], [off(1), off(2, 5000)], [osm(1, 20, [90])])
        self.assertEqual((b["F1"].get("confirmer"), b["F1"]["caps"], b["F2"]["confirmer"]), (None, [90], "radar"))

    def test_officiel_repete(self):
        self.assertEqual(len(croiser([], [off(1), off(2, 2), off(3, 3)], [osm(1, 0, [0])])[0]), 1)
        self.assertEqual(len(croiser([], [off(1), off(2, 40)], [osm(1, 0, [0]), osm(2, 40, [180])])[0]), 2)

    def test_osm_seul_ignore(self):
        self.assertEqual(croiser([], [], [osm(1)])[0], {})

    def test_sens(self):
        self.assertEqual(croiser([fiche(1)], [], [osm(1, 5, [180])])[0]["L1"]["confirmer"], "sens")
        b, _ = croiser([fiche(1)], [], [osm(1, 5, [180]), osm(2, 30, [10])])
        self.assertEqual((b["L1"]["caps"], b["L1"].get("confirmer")), ([0], None))
        self.assertEqual(croiser([fiche(1, flash="D")])[0]["L1"]["caps"], [0, 180])
        self.assertEqual(croiser([fiche(1, azimut="")], [], [osm(1, 5, [45])])[0]["L1"]["caps"], [45])

    def test_filtres(self):
        l, inconnus = R.lire_lufop([fiche(1, pays="IT"), fiche(2, nom="Radar Fixe FR Covoiturage"), fiche(3, nom="Truc")], JOUR)
        self.assertEqual((l, inconnus["Truc"]), ([], 1))


class Collecte(unittest.TestCase):
    POINTS = [(48.0 + i / 50, 2.0 + j / 50) for i in range(10) for j in range(10)]

    def serveur(self, fiches, pannes=0):
        reste = {"n": pannes}

        def lire(cle, z):
            if reste["n"]:
                reste["n"] -= 1
                return None
            return [f for f in fiches if z.contient(f["lat"], f["lng"])][:200]
        return lire

    def test_zone_pleine_recoupee(self):
        fiches = [dict(fiche(k), lat=48 + (k % 40) / 100, lng=2 + (k // 40) / 40) for k in range(600)]
        r, echecs, _ = lufop.collecter(self.POINTS, "x", self.serveur(fiches), 0)
        self.assertEqual((len(r), echecs), (600, []))

    def test_panne_passagere_puis_totale(self):
        f = [dict(fiche(k), lat=48.1, lng=2.1) for k in range(5)]
        self.assertEqual(len(lufop.collecter(self.POINTS, "x", self.serveur(f, 1), 0)[0]), 5)
        r, echecs, n = lufop.collecter(self.POINTS, "x", self.serveur(f, 999), 0)
        self.assertEqual((len(r), len(echecs)), (0, n))

    def test_liste_vide_suspecte(self):
        r, echecs, n = lufop.collecter(self.POINTS, "x", lambda c, z: [], 0)
        self.assertTrue(echecs)

    def test_reponses_de_l_api(self):
        import io
        import unittest.mock as mock
        z = lufop.Zone(48, 2, 50)
        for corps, attendu in ((b"null", []), (b"[]", []), (b"<html>erreur</html>", None), (b'{"error":"key"}', None), (b'[{"x":1}]', None), (b'[{"ID":"1"}]', [{"ID": "1"}])):
            with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(corps)), mock.patch("builtins.print"):
                self.assertEqual(lufop.interroger("x", z), attendu, corps)

    def test_cle_masquee(self):
        self.assertEqual(lufop.masquer("https://x?key=ab%2Fc et ab/c", "ab/c"), "https://x?key=*** et ***")


class Protections(unittest.TestCase):
    def base(self):
        f = [dict(fiche(k), lat=43 + (k % 60) / 10, lng=(k // 60) / 10) for k in range(3000)]
        offs = [dict(off(k), lat=43 + (k % 60) / 10, lon=(k // 60) / 10) for k in range(3000)]
        return f, offs

    def controle(self, f, offs, ancienne=(), echecs=(), zones=80):
        l, inconnus = R.lire_lufop(f, JOUR)
        b, bilan = R.croiser(R.reprendre(l, list(ancienne), list(echecs)), offs, [])
        return R.controler(b, l, list(ancienne), list(echecs), zones, inconnus, len(f), bilan, len(offs)), b

    def test_cas_normal(self):
        f, o = self.base()
        r, b = self.controle(f, o)
        self.assertEqual(r, [])
        self.assertEqual(self.controle(f, o, b)[0], [])

    def test_refus(self):
        f, o = self.base()
        _, b = self.controle(f, o)
        for nom, g in (("sans sens", [dict(x, azimut="", flash="") for x in f]), ("sans vitesse", [dict(x, vitesse="") for x in f]),
                       ("noms changés", [dict(x, name="Speed camera") if k % 50 == 0 else x for k, x in enumerate(f)]),
                       ("un carré à moitié vide", [x for k, x in enumerate(f) if not (44 <= x["lat"] < 45 and x["lng"] < 1.4 and k % 2)])):
            with self.subTest(nom):
                self.assertTrue(self.controle(g, [] if nom == "un carré à moitié vide" else o, b)[0])
        z = lufop.Zone(46, 1, 50)
        self.assertTrue(self.controle(f, o, b, [z] * 10)[0])

    def test_reprise_limitee_et_fins_de_troncon(self):
        z = lufop.Zone(48, 0, 50)
        r = {"id": "L9", "type": "fin de tronçon", "lat": 48.0, "lon": 0.0, "caps": [0], "maj": "2026-12-01"}
        self.assertEqual(R.reprendre([], [r], [z])[0]["cat"], "fin de tronçon")
        self.assertEqual(R.reprendre([], [dict(r, repris=4)], [z]), [])
        self.assertEqual(R.reprendre([], [r], []), [])

    def test_reprise(self):
        f, o = self.base()
        _, b = self.controle(f, o)
        z = lufop.Zone(44, 1, 50)
        r, n = self.controle([x for x in f if not z.contient(x["lat"], x["lng"])], [], b, [z])
        self.assertEqual({x["id"] for x in n}, {x["id"] for x in b if R.est_lufop(x)})
        self.assertEqual(max(x.get("repris", 0) for x in n), 1)


if __name__ == "__main__":
    unittest.main()
