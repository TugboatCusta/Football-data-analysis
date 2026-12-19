# The API as Vercel runs it, under /api like the Docker demo. Vercel serves the website's files itself (vercel.json).
from fastapi import FastAPI

from api.main import app as api

app = FastAPI(openapi_url=None)


# Vercel's CDN may answer repeat visits for five minutes without waking the database. Longer would hide new results
# after a refresh: the CDN isn't told when data is published. Browsers still check each time.
@app.middleware("http")
async def cache(request, call_next):
    response = await call_next(request)
    keep = request.method == "GET" and response.status_code == 200 and request.url.path != "/api/health"
    response.headers["Cache-Control"] = (
        "public, max-age=0, s-maxage=300, stale-while-revalidate=60" if keep else "no-store")
    return response


app.mount("/api", api)
