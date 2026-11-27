# Deploying to Firebase

Firebase Hosting serves only static files, so it can't run Flask or MySQL by itself. The standard setup has three parts:

```
Browser ──► Firebase Hosting (https://<project>.web.app)
               │  forwards every request (firebase.json "rewrites")
               ▼
            Cloud Run: the Flask app in a container (Dockerfile)
               │  unix socket
               ▼
            Cloud SQL: MySQL 8 database
```

All three are part of the same Google project that your Firebase project lives in.

The project already includes `Dockerfile`, `firebase.json`, `.firebaserc`, `firebase-public/` and `deployment/cloudrun.env.example.yaml`. The container has been tested locally in production mode.

> **Cost:** Cloud Run rewrites need the Firebase **Blaze (pay-as-you-go)** plan. Cloud Run has a monthly free tier, and a small demo site usually stays inside it. **Cloud SQL is not free.** The smallest MySQL instance (`db-f1-micro`) costs a few US dollars a month; check the current price on the Cloud SQL pricing page. New Google Cloud accounts usually get free trial credit. Set a **budget alert** under Billing → Budgets, and **stop or delete the Cloud SQL instance after your evaluation**.

Replace `PROJECT_ID` below with your Firebase project ID. Run the commands in PowerShell inside the project folder.

---

## 1. Install the tools (once)

```powershell
npm install -g firebase-tools
winget install Google.CloudSDK        # then open a NEW terminal
```

## 2. Create the project

1. Go to https://console.firebase.google.com and click **Add project**. Note the **Project ID**.
2. Open **Upgrade** and switch to the **Blaze** plan. This links billing.
3. In `.firebaserc`, replace `YOUR_FIREBASE_PROJECT_ID` with your project ID.

```powershell
firebase login
gcloud auth login
gcloud config set project PROJECT_ID
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com sqladmin.googleapis.com
```

## 3. Create the MySQL database (Cloud SQL)

```powershell
gcloud sql instances create bdf-mysql --database-version=MYSQL_8_0 --tier=db-f1-micro --region=asia-south1 --storage-size=10GB
gcloud sql databases create blood_donor_finder --instance=bdf-mysql
gcloud sql users create bdf_app --instance=bdf-mysql --password="CHOOSE_A_DB_PASSWORD"
```

Creating the instance takes about 5–10 minutes. `asia-south1` is Mumbai, the closest region to Karnataka.

## 4. Create the tables and admin account

Download the **Cloud SQL Auth Proxy** for Windows from https://cloud.google.com/sql/docs/mysql/sql-proxy, then run it in one terminal:

```powershell
.\cloud-sql-proxy.exe PROJECT_ID:asia-south1:bdf-mysql --port 3307
```

In a **second** terminal, in the project folder:

```powershell
$env:DB_HOST="127.0.0.1"; $env:DB_PORT="3307"; $env:DB_USER="bdf_app"
$env:DB_PASSWORD="CHOOSE_A_DB_PASSWORD"; $env:DB_NAME="blood_donor_finder"
$env:ADMIN_EMAIL="you@example.com"; $env:ADMIN_PASSWORD="StrongAdminPass1"
python -m flask --app app init-db          # add --seed for the 16 sample donors
```

Then stop the proxy with Ctrl+C.

## 5. Deploy the Flask app to Cloud Run

```powershell
Copy-Item deployment\cloudrun.env.example.yaml deployment\cloudrun.env.yaml
# Edit deployment\cloudrun.env.yaml: fill in every [ ] value. Use the same admin login as in step 4.

gcloud run deploy blood-donor-finder --source . --region asia-south1 --allow-unauthenticated `
  --add-cloudsql-instances PROJECT_ID:asia-south1:bdf-mysql `
  --env-vars-file deployment\cloudrun.env.yaml `
  --memory 512Mi --min-instances 0 --max-instances 2
```

The first deploy builds the container in the cloud, which takes a few minutes. It prints a `https://blood-donor-finder-....run.app` URL; open `/health` on it and check it shows `"database":"ok"`.

`cloudrun.env.yaml` is git-ignored and never copied into the image. For production, Secret Manager (`--set-secrets`) is the more secure option.

## 6. Put Firebase Hosting in front

```powershell
firebase deploy --only hosting
```

Open **https://PROJECT_ID.web.app**. That's your live site.

Updating later: run step 5 again for code changes. `firebase.json` rarely changes, so step 6 is needed only if it does.

---

## Notes

| Topic | Detail |
|---|---|
| Login cookie | Firebase forwards **only** a cookie named `__session`. `SESSION_COOKIE_NAME: "__session"` in the env file is required, or logins won't stick. |
| AI forecast | The federated model is trained while the container is built, so `/forecast` works immediately. Cloud Run's disk is temporary, so **Retrain now** lasts until the instance restarts. Redeploy to retrain permanently. |
| Mysuru hospital map | Map tiles load from OpenStreetMap; the app's security policy already allows them. |
| Cost control | `--min-instances 0` lets Cloud Run scale to zero when idle. Stop Cloud SQL when you don't need it: `gcloud sql instances patch bdf-mysql --activation-policy=NEVER` (start again with `ALWAYS`). |
| Test the container locally | `docker build -t blood-donor-finder .` then `docker run -p 8080:8080 --env-file .env -e DB_HOST=host.docker.internal -e SESSION_COOKIE_NAME=__session blood-donor-finder` and open http://localhost:8080. |
