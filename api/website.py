"""Serve the built React application and the API from one origin for the demo."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from api.main import app as api


class Website(StaticFiles):
    # Direct visits to React routes need the app shell. Unknown addresses use
    # the same shell to render the site's error page with an HTTP 404 status.
    pages = {"matches", "players", "track-record", "team", "teams", "league"}

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or Path(path).suffix:
                raise
            response = await super().get_response("index.html", scope)
            detail = path in {"player", "match"} and scope.get("query_string")
            if path not in self.pages and not detail:
                response.status_code = 404
            return response


app = FastAPI(openapi_url=None)
app.mount("/api", api)
app.mount("/", Website(directory="dist", html=True))
