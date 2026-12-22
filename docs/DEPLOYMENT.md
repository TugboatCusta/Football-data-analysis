# Putting FotGenie online

| Part | Service | What it holds |
|---|---|---|
| Website and API | Vercel | The built site and the Python API (`vercel.json`, `api/online.py`) |
| Website database | Neon | Only the tables and rows the site reads, about 120 MB |
| Working data | Cloudflare R2, private | The full database, saved provider pages and match files, about 170 MB per version |
| Updates | GitHub Actions | `.github/workflows/update-site.yml`, three times a week or by hand |

A failed refresh changes nothing online. New data replaces the old in one step, so visitors never see half an update.

## 1. Neon

1. Create a project with **Postgres 18** in **AWS Singapore**. `vercel.json` runs the API in Singapore too (`sin1`); change both if you choose another region.
2. Open the SQL editor and create the website's read-only user. Use a long random password:

   ```sql
   CREATE ROLE viewer LOGIN PASSWORD 'a-long-random-password';
   ALTER ROLE viewer SET default_transaction_read_only = on;
   ```

3. Press **Connect**, turn connection pooling **off**, and copy the owner's address. This is `SITE_DATABASE_URL`.

## 2. Cloudflare R2

1. Create a bucket and leave public access **off**.
2. Create an R2 API token with **Object Read & Write**, limited to that bucket.
3. Note the account ID, access key ID, secret access key and bucket name.

## 3. First upload, from the computer with the data

Add these to `.env`, which Git ignores:

```
R2_ACCOUNT_ID=
R2_ACCESS_KEY_ID=
R2_SECRET_ACCESS_KEY=
R2_BUCKET=
SITE_DATABASE_URL=
```

Then run:

```powershell
.venv\Scripts\pip install boto3
.venv\Scripts\python -m scripts.cloud save
.venv\Scripts\python -m scripts.cloud publish
```

## 4. GitHub

1. In **Settings → Secrets and variables → Actions**, add the same five names as repository secrets. `SPORTMONKS_API_TOKEN` and `FIRECRAWL_API_KEY` are needed too.
2. In the **Actions** tab, run **Update website** with the `refresh` task.
3. Once that works, add a repository **variable** named `REFRESH_ENABLED` with the value `true`. The site then updates every Monday, Tuesday and Thursday at 05:17 UTC.

Match heatmaps are updated by the same task. The first run downloads every season (about 320 MB) and later runs only this season. Their source, pannadata, has no licence. To take the heatmaps off the website, add a repository **variable** named `HEATMAPS_OFF` with the value `true` and run the `refresh` task. Delete the variable and run it again to bring them back.

The `prices` task fetches outdated Transfermarkt values. It only runs by hand and stops at the credit limit you enter.

Logs on a public repository are public, so they show step names only. The full logs are in the bucket under `logs/`.
GitHub pauses schedules after 60 days without activity in the repository; turn them back on in the Actions tab.

## 5. Vercel

1. Import the repository. Keep the root directory as it is; `vercel.json` sets up the rest.
2. Before deploying, add these environment variables:

   | Name | Value |
   |---|---|
   | `PGHOST` | Neon's **pooled** host (it contains `-pooler`) |
   | `PGPORT` | `5432` |
   | `PGDATABASE` | The Neon database name |
   | `PGUSER` | `viewer` |
   | `PGPASSWORD` | The password from step 1 |
   | `PGSSLMODE` | `require` |

3. Deploy. The first deployment is public straight away.
4. Check the home page, a player page opened directly by its address, `/api/health`, and an address that doesn't exist.

The API's answers are cached for about five minutes, so an update can take that long to appear.

## Working on your own computer afterwards

The online working data is now the newest copy. Download it before running a refresh locally:

```powershell
.venv\Scripts\python -m scripts.cloud load --replace   # overwrites the local tables
```

`save` refuses to overwrite newer online data unless you add `--replace`. The bucket keeps the last six versions.

## Before launch

- Get permission for, or replace, anything that belongs to others: player photos, club crests, video clips, and Transfermarkt and Sportmonks data.
- Vercel's free plan is for non-commercial use only.
