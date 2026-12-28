# Radars fixes et limitations de vitesse

## Radars fixes de France

`radars.json` rassemble les radars fixes de métropole. Il est refait entièrement chaque lundi à partir de trois sources :

- **[Lufop.net](https://lufop.net)**, source principale, par son [API](https://api.lufop.net), sous [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) ;
- la [liste officielle](https://www.data.gouv.fr/datasets/liste-des-radars-fixes-en-france/) du ministère de l'Intérieur, sous [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/) ;
- [OpenStreetMap](https://www.openstreetmap.org/copyright), © les contributeurs OpenStreetMap, sous ODbL 1.0.

**La base est distribuée sous ODbL 1.0** (voir `LICENSE`). Pour la réutiliser, citez : « Données : Lufop.net, ministère de l'Intérieur et contributeurs OpenStreetMap, ODbL 1.0 ».

| Champ | Contenu |
| :--- | :--- |
| `id` | `L` + numéro Lufop, ou `F` + numéro officiel si Lufop ne connaît pas ce radar |
| `type` | fixe, tourelle, discriminant, urbain, feu rouge, passage à niveau, tronçon (à l'entrée), chantier |
| `vma` | vitesse contrôlée, absente si inconnue |
| `lat`, `lon` | position |
| `caps` | directions de circulation contrôlées, en degrés ; absent si inconnues |
| `feu` | contrôle aussi le feu rouge |
| `confirmer` | `radar` : présence affirmée par une seule source ; `sens` : sources en désaccord |
| `maj` | dernière mise à jour chez Lufop |
| `repris` | semaines depuis la dernière lecture, si Lufop n'a pas répondu pour cette zone |

`etat.json` donne la date, le bilan du croisement et l'empreinte du fichier. `fins-de-troncon.json` sert au programme.

Au moindre doute sur une source, rien n'est publié et l'ancienne base reste en place.

    python3 essais.py                          les essais des règles, sans réseau
    CLE_LUFOP=... python3 radars.py            refait la base

## Cartes par département

`cartes.json` donne, pour chaque département disponible, l'adresse, la taille, la date et l'empreinte de sa carte. Les cartes sont dans les [versions publiées](https://github.com/saillmone/bipbip-donnees/releases). Ce sont des bases SQLite compressées : routes, limitations de vitesse et panneaux.

- Routes et limitations : © les contributeurs [OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL 1.0.
- Position des panneaux (table `panneau`) et vitesses baissées d'après ces panneaux (table `correction`) : photos de [Panoramax](https://panoramax.fr) et de ses contributeurs, [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/). Les vitesses d'OpenStreetMap restent intactes à côté.

**Les cartes sont distribuées sous ODbL 1.0.** Pour les réutiliser, citez : « Données : contributeurs OpenStreetMap, ODbL 1.0 ; Panoramax et ses contributeurs, Licence Ouverte 2.0 ».

## Avertissement

Ces données peuvent être incomplètes ou fausses. Elles ne dispensent jamais de respecter les limitations.
