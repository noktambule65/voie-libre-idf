# Voie libre · RER et Transilien

Horaires prévus des RER (A à E) et des lignes Transilien (H, J, K, L, N, P, R, U, V), avec leurs cars de
remplacement, préparés chaque nuit pour l'appli Voie libre. Ils complètent les trains et cars TER publiés par le
dépôt `voie-libre-donnees`. Même format de fichiers, mêmes codes de gares (codes UIC à 8 chiffres).

- **Sources** : SNCF, « Horaires des lignes Transilien » (GTFS) et sa table de transcodification des arrêts, licence ODbL.
- **Programme** : `programme/nuit.py`, lancé par la tâche « Horaires RER et Transilien » (`.github/workflows/nuit.yml`).
- **Publication** : branche `pages`, remplacée à chaque fois par un seul enregistrement (rien ne s'accumule).
- **Page de contrôle** : `index.html` de la publication (passages d'une gare, arrêts d'un train).

Les TER présents dans le fichier Transilien sont laissés de côté : ils sont déjà dans `voie-libre-donnees`.
Aucune donnée personnelle : seulement des horaires de trains, publics.
