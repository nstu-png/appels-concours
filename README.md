# Appels et concours pour Dominique de Bellefroid

Site personnel qui liste les grands concours, prix, biennales et salons pour la peinture et l'art textile, en français et en anglais. Il est hébergé gratuitement par GitHub Pages et se met à jour seul chaque matin (robot GitHub Actions).

## Contenu

- `index.html` : le site.
- `curated.json` : la liste de référence, vérifiée à la main, avec un niveau pour chaque appel (`reference`, `solid`, `visibility`).
- `update.py` : le robot. Chaque jour, il relit la page officielle de chaque appel de référence (date repérée, page modifiée) et consulte European Textile Network et On the Move pour signaler d'autres appels en peinture ou textile.
- `data.json` et `data.js` : les données produites par le robot (ne pas modifier à la main).
- `.github/workflows/update.yml` : le passage quotidien du robot (vers 6 h 15, heure de Bruxelles).

## Ajouter ou corriger un appel de référence

Ouvrir `curated.json` sur GitHub, cliquer sur le crayon, copier un bloc existant et l'adapter : titre, lien, source, date limite au format `AAAA-MM-JJ` (ou `null` si elle n'est pas annoncée), type (`prize`, `exhibition`, `residency`), discipline (`painting`, `textile`), niveau, notes en français et en anglais, date de vérification. Enregistrer avec « Commit changes ». Le changement apparaît au passage suivant du robot, ou tout de suite via l'onglet « Actions », « Mise à jour quotidienne des appels », « Run workflow ».

## Le suivi de Dominique

Statuts, notes et appels ajoutés sont enregistrés dans son navigateur, jamais sur GitHub. Pour les sauvegarder ou les passer sur un autre appareil : onglet « Mon suivi », « Exporter mon suivi », puis « Importer un suivi ».

## Si quelque chose ne va pas

- Une source marquée en rouge dans « À propos » : le site en question a changé ou était hors ligne ce jour-là. Les autres sources continuent de fonctionner.
- Le robot ne tourne plus : GitHub suspend les tâches planifiées d'un dépôt resté inactif 60 jours. Le robot publie chaque jour, ce qui garde le dépôt actif. En cas de suspension, un bandeau apparaît dans l'onglet « Actions » : cliquer sur « Enable workflow ».
- Le règlement officiel de chaque organisateur fait toujours foi.
