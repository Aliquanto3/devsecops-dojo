# Décisions à confirmer par Anaël

Fichier compagnon de `run-autonome.md` (règle 8) : une décision par section, avec la question, la réponse proposée et le statut.

## 13.2 → 13.3 · Trivy hors ligne : option, place, version (2026-12-21)

**Contexte.** Le dojo audite déjà les dépendances Python avec pip-audit et un extrait OSV figé de 1 Mo. La piste de la veille demandait d'ajouter Trivy « avec une base en miroir figée ». Le cadrage (`_bmad-output/planning-artifacts/cadrage/trivy-hors-ligne.md`) a tout mesuré sous Windows, Linux et macOS, réseau coupé, le 2026-12-21. Il a trouvé un piège : sans `--disable-telemetry`, Trivy contacte `check.trivy.dev` à chaque scan, même avec les options hors ligne.

**Questions et réponse proposée** (répondre par exemple « 1 B ; 2 a ; 3 ok ») :

1. **Quelle option ?**
   - A. Scanner les dépendances avec la base de Trivy figée : 157 Mo par mise à jour, publiés en release ; 2 Go installés par poste ; 17 sources de données à attribuer. Il retrouve les mêmes 5 failles que pip-audit.
   - B. Analyser la configuration seule (par exemple un Dockerfile), avec les règles embarquées dans le binaire (licence MIT) : 54 Mo d'archive, aucune base, aucune donnée à redistribuer. C'est une barrière nouvelle (conteneur en root, image `latest`).
   - C. Syft et Grype : 245 Mo par mise à jour, 4,3 Go par poste, deux outils à épingler. Ils ajoutent le tri par risque.
   - D. Rien dans l'application : la fiche seule, et Trivy au plus dans la CI du dépôt.
   - *Proposé : B.* C'est la seule option qui apprend quelque chose de neuf, sans poids ni licence à gérer.
2. **Où le placer ?**
   - (a) Outil du terminal, dans un nouveau scénario de la station 3, avec le `Dockerfile` ajouté par le setup.
   - (b) Nouveau job du pipeline simulé : il touche `pipeline.yaml`, les six écritures de CI des gabarits, les barrières et les empreintes.
   - *Proposé : (a).* On pourra passer à un job plus tard, sans rien refaire.
3. **Quelle version ?** Trivy 0.77.0, publiée le 2026-12-01 après la compromission de mars, avec sommes et signature Sigstore vérifiées. *Proposé : 0.77.0.*

**Statut :** tranché par Anaël le 2026-12-21 dans la session : « 1 B ; 2 a ; 3 ok » (option B, terminal dans un nouveau scénario de la station 3, Trivy 0.77.0). Avant la réponse : 13.3 (V8) ne démarre qu'après sa réponse. Elle réalignera d'abord ses critères sur l'option retenue, avec la date de la décision. Ni la release v0.3.0 ni les autres stories n'attendent cette décision.

## 13.3 · Échec du téléchargement de Trivy à l'installation (2026-12-21)

**Question.** Si le téléchargement de Trivy échoue (proxy qui bloque GitHub) ou si sa somme est fausse : arrêter toute l'installation, comme pour gitleaks, ou la terminer sans Trivy ?

**Statut :** tranché par Anaël le 2026-12-21 dans la session : **continuer sans Trivy**. Un avertissement en français ; rien de suspect n'est installé ; le scénario Trivy est indisponible avec sa raison, et le Diagnostic dit comment réparer.

## 11.5 · Publication de v0.3.0 (2026-12-21)

**Statut :** accord anticipé d'Anaël dans la session, le 2026-12-21 vers 11 h, avant son départ à 15 h : « Je t'autorise aussi la publication en anticipé ». L'orchestrateur pose le tag annoté `v0.3.0` et publie la release GitHub sans nouvel accord, seulement si la CI de `main` est verte sur les trois OS sur le commit tagué (règle 9). Sinon, rien n'est publié et l'état est consigné pour son retour.
