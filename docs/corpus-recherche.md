# Recherche pour le corpus RAG

> **Statut (21/12/2026) : seules les informations officielles et fiables ont été copiées
> dans `data/procedures/bourse/procedure.md` et `data/procedures/inscription/procedure.md`.**
> Les règles de démonstration utilisées par `rules.yaml` y restent, marquées « non officielle ».
> `stage` n'a pas changé (aucune source officielle). Ce qui manque est listé en section 5.
> Recherche faite le 21/12/2026. Chaque information indique sa source et si elle est
> **officielle** (site de l'établissement ou d'un organisme public) ou **secondaire**
> (presse, blog : à confirmer). Les textes sont reformulés, pas recopiés.
> Ce fichier est dans `docs/` exprès : le loader du RAG ne le lit pas.

---

## 1. Inscription — ENSET Mohammedia

Source principale : site officiel https://enset-media.ac.ma (Université Hassan II de Casablanca).

### Ce qui a été trouvé

**a) Inscription en 1re année du cycle ingénieur (admis du concours CNC)** — officiel
Source : https://enset-media.ac.ma/inscription-en-1ere-annee-du-cycle-ingenieur-des-etudiants-issus-du-cnc/ (publiée le 18/09/2026)
- L'inscription définitive se fait sur place, à une date et un créneau fixés (en 2026 : le 15/09, de 9 h à 12 h).
- Pièces du dossier :
  - formulaire d'inscription rempli et signé (à télécharger sur le site) ;
  - original du bac et 2 copies ;
  - lettre d'affectation ;
  - 1 extrait d'acte de naissance (nom exact en arabe et en français) ;
  - 2 photocopies de la CIN ;
  - 2 enveloppes timbrées à l'adresse du candidat, dont une recommandée ;
  - 2 photos d'identité récentes ;
  - originaux des relevés de notes du cycle bac + 2, avec copies ;
  - attestation d'assurance ;
  - engagement légalisé de respect du règlement intérieur (à télécharger) ;
  - 1 dossier plastifié blanc.

**b) Inscription en master (admis au concours d'accès)** — officiel
Source : https://enset-media.ac.ma/resultats-definitifs-dadmission-pour-lacces-aux-masters-de-lenset-de-mohammedia-2026-2027/ (publiée le 30/09/2026)
- Les candidats de la liste principale se présentent à l'école à une date fixée (en 2026 : le 07/10, de 9 h à 12 h, heure de rigueur).
- Les candidats de la liste d'attente se présentent le même jour avec une copie de la CIN ; les résultats de la liste d'attente sont affichés à 13 h.
- Le dossier doit contenir une **attestation administrative de non-emploi** délivrée par les autorités, datée de 3 mois au maximum. Une déclaration sur l'honneur n'est pas acceptée.
- Autres pièces citées : engagement d'inscription légalisé, formulaire d'inscription, règlement intérieur légalisé, attestation d'assurance, fiche d'inscription OPI. La liste complète est dans un fichier Word `.doc` (non lu : ancien format).
- Toute fausse déclaration, à n'importe quelle étape, entraîne le rejet définitif de la candidature.

**c) Inscription en Licence d'Éducation (SES-SEG)** — officiel
Source : https://enset-media.ac.ma/liste-des-candidats-admis-pour-lacces-a-la-premiere-annee-de-la-licence-deducation-specialite-enseignement-secondaire-en-sciences-economiques-et-gestion-le-sesseg/ (publiée le 16/09/2026)
- Pièces proches du cycle ingénieur ; la chemise est orange. Le dossier doit obligatoirement contenir toutes les pièces.

**d) Accès au cycle ingénieur (pré-candidature)** — officiel
Source : https://enset-media.ac.ma/cycle-ingenieur/
- Pré-candidature en ligne, période indicative du 27 juin au 15 juillet, susceptible de changer.
- Épreuves des années précédentes disponibles sur la page.

**e) Attestation d'assurance** — officiel
Source : https://enset-media.ac.ma/procedure-dobtention-du-certificat-dassurance/ (14/09/2026)
- Souscription en ligne sur sicareme.com pour une prime de 53 DH, frais de paiement inclus ; le certificat est à imprimer et à présenter à l'inscription.
- ⚠️ Les pages master et SES-SEG renvoient vers un autre site (assurance-etudiant.prevas.ma). **À clarifier avec l'école.**

**f) Contact** : contact@enset-media.ac.ma — https://enset-media.ac.ma/contact/

### Ce qui n'a PAS été trouvé
- Aucune page sur la **réinscription** (2e et 3e années).
- Pas de frais d'inscription publiés.
- Le menu « Admissions » du site n'a pas de contenu (lien vide).

---

## 2. Stage — ENSET Mohammedia

### Ce qui a été trouvé
**Rien d'officiel.** La recherche interne du site de l'ENSET ne renvoie aucune page pour
« stage », et aucune pour « convention » liée aux stages. Une recherche web ne trouve pas non plus de procédure de stage de l'ENSET.
Les règles de stage sont probablement dans l'espace étudiant (https://scolarite.enset-media.ac.ma/espaceetudiant/, connexion requise) ou dans les documents des filières.

Les modèles de convention trouvés sur le web viennent **d'autres établissements** (FST
Mohammedia, ENSAM Meknès, EST Salé) et ne s'appliquent pas à l'ENSET.

### Options à décider
1. **Demander la procédure à l'école** (scolarité ou responsable des stages de la filière), puis l'intégrer comme source officielle. C'est l'option la plus fiable.
2. **Garder un corpus fictif**, clairement marqué « procédure fictive », écrit sur le modèle des pratiques courantes : convention tripartite, signatures, délai avant le début du stage, encadrants, rapport et soutenance.
3. Mélanger les deux : la partie fictive en attendant, remplacée dès que l'école répond.

---

## 3. Bourse — bourse nationale de l'enseignement supérieur (Maroc)

Organisme : ONOUSC (Office national des œuvres universitaires sociales et culturelles).
Demande sur le portail Minhaty.

⚠️ **Accès aux sources officielles :**
- https://www.onousc.ma/Bourses-de-premier-cycle-au-Maroc : n'a pas répondu (délai dépassé, 4 essais) ;
- https://www.minhaty.ma/ : accès automatique bloqué (403, protection Cloudflare) ;
- **source officielle lue :** Université Cadi Ayyad, https://www.uca.ma/fr/page/bourses-universitaires (pas de date de mise à jour visible).

**Il faut vérifier toi-même `onousc.ma` et `minhaty.ma` dans ton navigateur avant d'utiliser ces informations.**

### Éligibilité
| Règle | Source | Type |
|---|---|---|
| Nationalité marocaine | UCA ; h24info (24/07/2025) | officiel + presse |
| Moins de 26 ans à la session normale du bac | UCA ; h24info | officiel + presse |
| Bac obtenu l'année en cours (candidat régulier ou libre selon h24info) | UCA ; h24info | officiel + presse |
| Inscription au RNP (rnp.ma) et au RSU (rsu.ma) | UCA ; h24info | officiel + presse |
| Inscription dans un établissement public d'enseignement supérieur ou de formation professionnelle | UCA ; h24info | officiel + presse |
| Ne pas exercer d'activité professionnelle ni être salarié (master et doctorat : non fonctionnaire ni employé) | UCA ; h24info | officiel + presse |
| Atteindre le seuil de mérite fixé par la commission nationale (valeur non publiée) | UCA | officiel |

### Critères d'attribution
- Situation sociale et économique de la famille et mérite. **Aucun seuil chiffré publié** dans les sources lues.
- Depuis 2025-2026, la gestion est centralisée par une commission nationale (et non plus provinciale). Source : h24info, presse, https://h24info.ma/?p=935696
- Base juridique citée : décret n° 2.18.512, modifié en 2023 (h24info, presse).
- Des guides affirment que l'attribution repose sur le score RSU : **non confirmé par une source officielle**.

### Montants (UCA, officiel, année non indiquée ; total confirmé par h24info pour 2025-2026)
Versés en 3 tranches :

| Cycle | Tranches 1 et 2 | Tranche 3 | Total / an |
|---|---|---|---|
| Licence, bourse complète (parents à plus de 20 km) | 1 900,20 DH chacune | 2 533,60 DH | 6 334 DH |
| Licence, demi-bourse (parents à moins de 20 km) | 950,10 DH chacune | 1 266,80 DH | 3 167 DH |
| Master (avoir déjà eu une bourse en licence) | 2 200 DH chacune | 2 933 DH | 7 333 DH |
| Doctorat (une seule fois, critère d'excellence, environ 70 % de couverture) | 3 664 DH chacune | 4 861 DH | 12 189 DH |

Les totaux master et doctorat sont **calculés** à partir des tranches de l'UCA. Un guide (secondaire) annonce 7 334 et 12 154 DH : écart à vérifier.

### Procédure
- Demande **uniquement en ligne** sur www.minhaty.ma (UCA ; h24info).
- Deux façons de s'identifier : via le RNP (recommandé) ou via la CIN (UCA).
- Calendrier 2025-2026 : du 14 juillet au 30 septembre 2025 (h24info, presse). **Le calendrier 2026-2027 n'a pas été trouvé.**
- Les justificatifs sont des PDF scannés et lisibles ; une pièce illisible peut entraîner le rejet. Cette règle vient d'un document ONOUSC sur les bourses à l'étranger (2020-2021) : **à confirmer** pour la bourse nationale.

### Réclamations (UCA, officiel)
- Consulter d'abord les remarques sur e-bourse-maroc.onousc.ma.
- Les réclamations passent par le point focal des bourses de l'établissement, puis par l'ONOUSC.
- Cas cités : transfert (bourse bloquée tant que ce n'est pas régularisé), CNSS (passer au service des bourses), double bac, besoins spécifiques (attestation du ministère de la Solidarité), OFPPT, correction des résultats, récupération de bourse, non-inscription, données incorrectes (nom, date de naissance, CNE, année du bac).

### Non trouvé
Liste officielle des pièces de la campagne 2026-2027, calendrier 2026-2027, modalités de paiement (carte, dates de versement), règles de maintien, redoublement et suppression.

---

## 4. Ce qu'il faut décider avant de remplir `data/procedures/`

1. **Inscription** : quelle procédure modéliser (cycle ingénieur CNC, master, ou les deux) ? Proposition : une procédure « inscription » centrée sur le cycle ingénieur, avec une section master.
2. **Stage** : option 1, 2 ou 3 (section 2) ?
3. **Bourse** : vérifier onousc.ma et minhaty.ma dans ton navigateur ; garder seulement ce qui est confirmé, en marquant « officiel » ou « à confirmer ».
4. **Statut des fichiers** : un fichier issu de ces sources sera marqué **officiel, avec la source et la date**, et non plus « procédure fictive ». Une partie fictive, si on en garde une, reste marquée comme telle.
5. **Cohérence avec `rules.yaml`** (Étudiant 3) : par exemple, la bourse réelle n'exige pas forcément les 4 pièces du `rules.yaml` actuel. Il faudra aligner les deux.
6. **Examen de la tâche 1** : renommer une section casse les questions ; il faudra mettre à jour `rag_questions.yaml` en même temps.

---

## 5. Ce qui manque : à chercher ailleurs ou à demander à l'école

### À demander à l'ENSET (scolarité, responsable des stages, contact@enset-media.ac.ma)
**Stage (priorité : rien d'officiel aujourd'hui)**
1. Le modèle de convention de stage de l'ENSET (fichier Word ou PDF).
2. La procédure : qui remplit, qui signe (étudiant, entreprise, école), où et comment déposer.
3. Le délai de dépôt avant le début du stage.
4. Les types de stages et leur durée : initiation, technique, fin d'études (PFE), par filière.
5. L'encadrement : encadrant en entreprise et encadrant pédagogique, et leur rôle.
6. Le rapport et la soutenance : format, dates, jury, évaluation.
7. L'assurance pendant le stage : quelle attestation, et qui la fournit.
8. La modification ou l'annulation d'une convention en cours.

**Inscription**
9. La procédure de **réinscription** (2e et 3e années) : dates, pièces, en ligne ou sur place.
10. Les frais d'inscription, s'il y en a.
11. Le site d'assurance à utiliser : sicareme.com (53 DH) ou assurance-etudiant.prevas.ma. Les pages de l'école se contredisent.
12. La liste complète des pièces du master : le fichier `liste_de_pieces_a_fournir_master-_2026-2027.doc` (ancien format Word, non lu automatiquement ; il suffit de l'ouvrir et de le copier).
13. L'autorisation d'utiliser ces informations, et les documents de l'école, dans le corpus du projet.

### À vérifier soi-même dans un navigateur (sites qui bloquent l'accès automatique)
14. https://www.onousc.ma/Bourses-de-premier-cycle-au-Maroc : le barème officiel de l'ONOUSC (à comparer avec la page de l'UCA) et les conditions.
15. https://www.minhaty.ma/ : la liste officielle des justificatifs, le calendrier de la campagne 2026-2027, et la FAQ.
16. https://e-bourse-maroc.onousc.ma : le suivi d'une demande et la signification des remarques.

### À chercher sur d'autres sites officiels
17. **Bourse, critère d'attribution** : le score RSU est-il utilisé depuis 2025-2026 ? Seuils ? À chercher dans le texte du décret n° 2.18.512 modifié et dans ses textes d'application (site du ministère de l'Enseignement supérieur, Bulletin officiel).
18. **Bourse, maintien et suppression** : que se passe-t-il en cas de redoublement, d'abandon ou de changement de filière ? Règles de paiement (dates des tranches, carte ou compte) : site ONOUSC, ou pages « bourses » d'autres universités (UH2C, UM5…).
19. **Stage, cadre général** : les règles de l'Université Hassan II de Casablanca, dont dépend l'ENSET (site univh2c.ma), en attendant la réponse de l'école.

### À aligner dans l'équipe
20. Avec l'Étudiant 3, mettre `rules.yaml` en accord avec les vraies pièces. Par exemple, l'inscription au cycle ingénieur exige le bac, les relevés bac + 2, l'acte de naissance et la lettre d'affectation, alors que `rules.yaml` vérifie aujourd'hui seulement la CIN, le diplôme et le relevé.
