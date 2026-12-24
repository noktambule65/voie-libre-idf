# Voie libre · RER et Transilien

Horaires prévus des RER (A à E) et des lignes Transilien (H, J, K, L, N, P, R, U, V), avec leurs cars de
remplacement, préparés chaque nuit pour l'appli Voie libre. Ils complètent les trains et cars TER publiés par le
dépôt `voie-libre-donnees`. Même format de fichiers, mêmes codes de gares (codes UIC à 8 chiffres).

- **Sources** : SNCF, « Horaires des lignes Transilien » (GTFS) et sa table de transcodification des arrêts, licence ODbL.
- **Programme** : `programme/nuit.py`, lancé par la tâche « Horaires RER et Transilien » (`.github/workflows/nuit.yml`),
  à 22 h 33 et 23 h 33 (heure d'hiver), puis à 3 h 43, 4 h 43, 5 h 43, 6 h 43, 9 h 37, 12 h 37 et 15 h 37 (GitHub les
  lance en ce moment avec 5 h 40 à 7 h 30 de retard). Le fichier Transilien ne change qu'une fois par semaine : le
  jour est publié dès le premier passage après minuit, et republié si le fichier change dans la journée.
- **Garde-fou** : un fichier dont un jour de la période (aujourd'hui et les 7 jours suivants) n'a aucun train ni car
  n'est pas publié ; la tâche échoue (courriel de GitHub) et la publication précédente reste en ligne. Une baisse, même
  très forte (grève longue, intempéries, travaux), est publiée : les jours qui ont perdu plus de 10 % de leurs trains
  sont seulement signalés, dans le journal et sur la page de contrôle. Lancement à la main : « forcer » publie sans
  contrôle, « essai » prépare et contrôle sans rien publier.
- **Publication** : branche `pages`, remplacée à chaque fois par un seul enregistrement (rien ne s'accumule).
- **Page de contrôle** : `index.html` de la publication (passages d'une gare, arrêts d'un train).

Les TER présents dans le fichier Transilien sont laissés de côté : ils sont déjà dans `voie-libre-donnees`.
Aucune donnée personnelle : seulement des horaires de trains, publics.
