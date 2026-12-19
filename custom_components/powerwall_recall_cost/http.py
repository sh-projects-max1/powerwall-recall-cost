"""Serve the report files, to signed-in users or by signed link."""

from __future__ import annotations

import re
from pathlib import Path

from aiohttp import web
from homeassistant.components.http import HomeAssistantView

from .const import REPORT_FILE_RE, REPORT_URL


class ReportView(HomeAssistantView):
    url = REPORT_URL.format(filename="{filename}")
    name = "api:powerwall_recall_cost:report"
    requires_auth = True

    def __init__(self, folder: str) -> None:
        self._folder = Path(folder)

    async def get(self, request: web.Request, filename: str) -> web.StreamResponse:
        hass = request.app["hass"]
        if not re.fullmatch(REPORT_FILE_RE, filename):
            return web.Response(status=404)
        path = self._folder / filename
        if not await hass.async_add_executor_job(path.is_file):
            return web.Response(status=404)
        return web.FileResponse(path, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
