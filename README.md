# Radars fixes de France

`radars.json` rassemble les radars fixes, chaque lundi, à partir de deux sources :

- la [liste officielle](https://www.data.gouv.fr/datasets/liste-des-radars-fixes-en-france/) du ministère de l'Intérieur, sous [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/) ;
- [OpenStreetMap](https://www.openstreetmap.org/copyright), © les contributeurs OpenStreetMap, sous [ODbL](https://opendatacommons.org/licenses/odbl/).

Le fichier fusionné est distribué sous ODbL.

| Champ | Contenu |
| :--- | :--- |
| `id` | `F` + numéro officiel, ou `O` + identifiant OpenStreetMap |
| `type` | fixe, tourelle, discriminant, urbain, feu rouge, passage à niveau, tronçon |
| `vma` | vitesse contrôlée, absente si inconnue |
| `lat`, `lon` | position |
| `caps` | directions contrôlées en degrés, absent si inconnues |

`etat.json` donne la date de vérification, le nombre de radars et l'empreinte du fichier.

Ces données peuvent être incomplètes ou fausses. Elles ne dispensent jamais de respecter les limitations.
