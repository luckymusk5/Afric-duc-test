# Afric’Éduc — Gestion des passages

Application web de suivi des entrées et sorties d’élèves à l’aide de badges QR tournants. Ce guide couvre uniquement les pages web pour l’administration et les élèves, le scanner web, l’API, la base de données et le lancement avec Docker. Les applications mobiles ne font pas partie du périmètre décrit ici.

## Ce que fait le projet

- **Administration** : gérer les élèves, leurs comptes, leurs parents de contact et leurs badges; consulter les passages, anomalies et statistiques.
- **Élève** : se connecter à son espace web et afficher son QR personnel, renouvelé toutes les 15 secondes.
- **Scanner web** : lire le QR présenté par l’élève et transmettre le passage à l’API.
- **Serveur** : vérifier les badges, les rôles et les passages, puis conserver les données dans PostgreSQL.

## Schémas

### Cas d’utilisation

![Diagramme de cas d’utilisation](cas_utilisation_passage.png)

### Séquence d’un passage

![Diagramme de séquence](sequence_passage.png)

Les deux images PNG se trouvent à la racine du dépôt. Gardez-les avec ce README lors d’un commit pour qu’elles s’affichent sur GitHub.

## Technologies

| Partie | Technologies | Rôle |
|---|---|---|
| Interface web | React, Vite, JavaScript | Pages d’administration, espace élève et scanner navigateur |
| API | Python, Django, Django REST Framework | Authentification, règles métier, permissions et validation des données |
| Données | PostgreSQL | Stockage des comptes, élèves, badges et passages |
| QR élève | Service Python dédié | Génération du jeton tournant sans exposer la clé du badge à l’interface web |
| Reverse proxy | Caddy | Routage vers le frontend et l’API, en-têtes de sécurité et HTTPS local |
| Exécution | Docker Compose | Démarrage coordonné des services web et de la base |

Cette architecture sépare l’interface, l’API, la base de données et la génération des QR. L’ORM Django et les permissions côté serveur centralisent les règles d’accès plutôt que de s’en remettre à l’affichage du navigateur.

## Installation et lancement avec Docker

### Prérequis

- Git
- Docker Desktop démarré, avec Docker Compose v2 et les conteneurs Linux activés
- PowerShell sous Windows (ou un terminal équivalent pour les commandes Docker)

### 1. Récupérer le projet

```powershell
git clone https://github.com/luckymusk5/Afric-duc-test.git
Set-Location Afric-duc-test
```

Si le dépôt est déjà présent sur votre ordinateur, placez-vous simplement dans son dossier.

### 2. Créer le fichier local de configuration

Copiez le modèle, qui ne contient pas de secrets réels :

```powershell
Copy-Item .env.example .env
```

Générez des secrets aléatoires dans PowerShell. Copiez les valeurs affichées dans les variables correspondantes de `.env`; ne les publiez pas et ne les ajoutez jamais à Git.

```powershell
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
function New-UrlSafeSecret([int]$ByteCount) {
    $bytes = New-Object byte[] $ByteCount
    $rng.GetBytes($bytes)
    [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}
"POSTGRES_PASSWORD=$(New-UrlSafeSecret 32)"
"DJANGO_SECRET_KEY=$(New-UrlSafeSecret 48)"
"BADGE_SECRET_KEY=$(New-UrlSafeSecret 32)"
"QR_SERVICE_TOKEN=$(New-UrlSafeSecret 32)"
"QR_DB_PASSWORD=$(New-UrlSafeSecret 32)"
"DEMO_ADMIN_PASSWORD=$(New-UrlSafeSecret 24)"
"DEMO_AGENT_PASSWORD=$(New-UrlSafeSecret 24)"
"DEMO_STUDENT_PASSWORD=$(New-UrlSafeSecret 24)"
```

Dans `.env`, renseignez ces huit valeurs. Gardez `DEBUG=0`, `VITE_API_URL=/api` et `SECURE_COOKIES=1`. `AI_API_KEY` est facultative; laissez-la vide si vous n’utilisez pas les fonctions de synthèse par IA. Les mots de passe de démonstration générés sont longs et conviennent aux comptes locaux.

> **Important :** conservez `DJANGO_SECRET_KEY` et `BADGE_SECRET_KEY` en lieu sûr. La première protège notamment les données MFA chiffrées; la seconde est indispensable pour déchiffrer les secrets de badge déjà stockés. Ne changez pas ces clés après avoir créé les données sans prévoir leur rotation.

### 3. Construire et démarrer les services

```powershell
docker compose up --build -d
docker compose ps
```

Attendez que PostgreSQL soit indiqué comme `healthy` et que les services soient démarrés. Le conteneur backend applique les migrations et configure le compte de lecture du service QR au démarrage. Caddy relaie `/api` vers Django et les pages vers le frontend.

En cas de problème au démarrage, consultez les journaux :

```powershell
docker compose logs --tail 100 backend
docker compose logs --tail 100 frontend
docker compose logs --tail 100 db
```

### 4. Créer les comptes et les données de démonstration

Les comptes et les élèves de démonstration ne sont pas créés automatiquement. Une fois les services démarrés, exécutez :

```powershell
docker compose exec backend python manage.py seed_demo
```

Cette commande est idempotente : elle crée les comptes `admin-demo` et `agent-demo`, ainsi que des élèves et des données d’exemple. Les mots de passe sont ceux définis dans `DEMO_ADMIN_PASSWORD` et `DEMO_AGENT_PASSWORD` dans `.env`. Le compte élève n’est pas créé pour ces élèves par défaut.

Pour créer 20 comptes élèves de test avec badges actifs, utilisez le mot de passe aléatoire d’au moins 12 caractères défini dans `DEMO_STUDENT_PASSWORD` dans votre `.env`, puis lancez :

```powershell
docker compose exec backend python manage.py seed_test_students --count 20 --test-database
```

La commande crée des élèves répartis entre deux établissements et quatre classes, cinq fiches parent partagées, les badges et les fenêtres d’entrée/sortie. Elle peut être relancée sans dupliquer ces fiches. Les 20 comptes utilisent le même mot de passe de test; l’identifiant du premier est affiché. Le mot de passe n’est pas affiché : consultez `DEMO_STUDENT_PASSWORD` dans votre `.env`. Les élèves se connectent sans MFA.

> **Attention :** `--test-database` est une confirmation explicite, pas une détection automatique de l’environnement. Vérifiez que Compose pointe vers une base locale ou de test avant d’exécuter la commande. Une nouvelle exécution peut réactiver les comptes de test existants et réinitialiser leur mot de passe.

Vérification manuelle rapportée : le seeder a été exécuté, les identifiants de test ont fonctionné, l’API du badge a répondu `200` et aucune erreur Django n’a été signalée. La suite complète de tests n’a pas été lancée.

### 5. Ouvrir les pages web

- Administration et connexion : [http://localhost:5173/](http://localhost:5173/)
- Connexion élève : [http://localhost:5173/eleve](http://localhost:5173/eleve)
- Scanner navigateur : [http://localhost:5173/scanner](http://localhost:5173/scanner)
- API, via le même domaine : [http://localhost:5173/api/](http://localhost:5173/api/)

Pour le développement local, utilisez `localhost`, pas une adresse HTTP exposée sur un réseau partagé. Caddy fournit aussi HTTPS local sur `https://localhost:5174`; son certificat local doit être approuvé par le navigateur avant usage. Pour un déploiement réel, configurez un nom de domaine et un certificat TLS de confiance.

### 6. Tester la connexion élève

1. Connectez-vous avec `admin-demo` et le mot de passe de démonstration.
2. À la première connexion, configurez le MFA en scannant le QR d’enrôlement avec une application compatible TOTP, puis saisissez le code à six chiffres. Conservez les codes de secours affichés à cette étape.
3. Dans la gestion des comptes élèves, sélectionnez un élève de démonstration et créez son compte avec un mot de passe d’au moins huit caractères. Si l’élève n’a pas encore de parent associé, choisissez ou créez sa fiche parent.
4. Notez l’identifiant élève affiché par l’administration, puis ouvrez `/eleve` et connectez-vous avec cet identifiant et le mot de passe choisi.
5. La connexion élève ne demande pas de MFA; son espace affiche ensuite son QR tournant.

Le compte `agent-demo` utilise lui aussi le mot de passe défini dans `.env`; seuls les comptes administrateurs doivent enrôler le MFA.

La commande de génération se trouve dans `backend/passage/management/commands/seed_test_students.py`; versionnez ce fichier avec `docker-compose.yml`, `.env.example` et `README.md`. Le `.env` contenant le vrai mot de passe reste ignoré par Git. Pour pousser le code de seed, ajoutez ces fichiers à votre commit; sur une autre machine, créez son `.env`, démarrez Compose puis exécutez la même commande. Un push GitHub ne publie pas la base de données : le seed doit être lancé explicitement sur chaque base de test.

Pour un téléphone sur le même réseau Wi-Fi, ouvrez `http://<IP-DE-CETTE-MACHINE>:5173/eleve`; trouvez l’adresse avec `ipconfig` et autorisez le port TCP `5173` dans le pare-feu Windows si nécessaire. Pour un accès depuis Internet, déployez l’application et PostgreSQL sur un serveur, configurez un domaine HTTPS et lancez la commande sur la base de test distante; ne rendez pas directement PostgreSQL public.

## Commandes utiles

Les tests backend peuvent être lancés dans le conteneur :

```powershell
docker compose exec backend python manage.py test passage
```

Vérifier que les migrations correspondent aux modèles :

```powershell
docker compose exec backend python manage.py makemigrations passage --check --dry-run --noinput
```

La GitHub Action exécute également les tests prioritaires et la suite backend, vérifie les migrations et construit le frontend avec `npm ci` et `npm run build`.

Arrêter les services sans supprimer la base de données :

```powershell
docker compose down
```

La base est conservée dans un volume Docker. **`docker compose down -v` supprime ce volume et les données locales.**

## Sécurité

- **Mots de passe** : Django les hache avec son mécanisme de hachage de mots de passe (PBKDF2 par défaut), et ne les stocke pas en clair. Les formulaires de création de compte appliquent les validateurs Django, dont une longueur minimale de huit caractères.
- **Tentatives et messages de connexion** : Django Axes limite les échecs de connexion (cinq échecs par adresse IP avant verrouillage); la route de connexion par jeton est limitée à cinq requêtes par minute. Pour une première erreur d’identifiant ou de mot de passe, le message ne révèle pas si le compte existe. Les échecs MFA sont aussi limités et peuvent verrouiller temporairement le compte.
- **MFA** : le MFA est réservé aux comptes administrateurs. Les élèves et agents se connectent avec leur identifiant et mot de passe. Le secret TOTP admin est chiffré en base et les codes de secours sont hachés; un code TOTP déjà utilisé est refusé. Le challenge initial expire après cinq minutes.
- **Sessions** : l’interface web utilise une session Django dans un cookie `HttpOnly`, `SameSite=Lax` et sécurisé selon la configuration, avec protection CSRF pour les requêtes de modification. La session expire au bout de huit heures; la déconnexion demande sa fermeture au serveur et efface l’état de l’interface. Les jetons JWT historiques ont une durée limitée et peuvent être révoqués.
- **Rôles et cloisonnement** : les permissions sont contrôlées par l’API, pas seulement par les boutons affichés. Les requêtes d’élèves et les identifiants de badge sont limités par le serveur au compte concerné; un élève ne peut pas obtenir le QR d’un autre en modifiant une adresse.
- **Validation et injections** : les entrées sont validées par Django REST Framework et les serializers. Les accès aux données utilisent l’ORM Django plutôt que de construire des requêtes SQL avec du texte utilisateur. React échappe par défaut le texte rendu; la politique CSP de Caddy interdit notamment les scripts et objets externes.
- **Secrets et chiffrement** : les secrets d’environnement sont conservés dans `.env`, ignoré par Git; `.env.example` ne contient que des valeurs vides ou indicatives. Le secret de badge est chiffré en base avec AES-256-GCM et une clé `BADGE_SECRET_KEY` distincte. Le QR contient une signature HMAC-SHA-256 tronquée, change à chaque créneau de 15 secondes et est validé par le serveur. Le service QR et son accès en lecture à la base sont isolés dans le réseau Docker privé.
- **Transport et conteneurs** : Caddy ajoute une politique CSP et des en-têtes de sécurité. Le backend tourne dans un conteneur non privilégié; le port Django n’est exposé qu’en local. En production, utiliser HTTPS avec un certificat approuvé, définir précisément les hôtes et origines autorisés, et activer les options de sécurité HTTPS après vérification de la configuration.

Ces mesures réduisent les risques, mais ne remplacent pas un audit de sécurité ni une configuration de production. Protégez les fichiers `.env` et les sauvegardes. Une perte ou une modification des clés peut rendre les secrets chiffrés impossibles à récupérer.

## Mode dégradé

Le mode dégradé complet n’a pas été terminé ni validé comme parcours fiable sans réseau. Le scanner web contient des briques de file locale et de synchronisation, mais elles ne doivent pas être considérées comme une garantie qu’un établissement peut continuer toutes ses opérations hors ligne. La priorité du travail a été la gestion des comptes administrateur et élèves, leurs pages web et la réalisation de la vidéo de présentation.

## Ce qui reste à terminer

- Réaliser et tester de bout en bout le mode dégradé, notamment les coupures réseau, la reprise de synchronisation et les conflits.
- Effectuer les essais fonctionnels avec des comptes de démonstration et des utilisateurs représentatifs d’un établissement.
- Déployer avec un domaine, un certificat TLS de confiance, des secrets dédiés et une politique de sauvegarde et de rotation des clés.

## Arrêt et remise à zéro

Arrêter les conteneurs en gardant les données :

```powershell
docker compose down
```

Redémarrer plus tard :

```powershell
docker compose up -d
```

Pour supprimer aussi les données PostgreSQL de démonstration, après avoir vérifié que vous n’en avez plus besoin :

```powershell
docker compose down -v
```
