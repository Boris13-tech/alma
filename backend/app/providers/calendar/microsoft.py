"""Calendrier Microsoft Graph (/me/calendarView, /me/events)."""
from __future__ import annotations

from datetime import datetime

import httpx

from app.core.errors import ProviderFailure
from app.core.time import ensure_utc
from app.providers.calendar.base import CalendarEventDTO
from app.providers.http import client_http, echec_reseau, lire_json
from app.providers.oauth_flow import GRAPH_ROOT
from app.providers.user_tokens import ContexteUtilisateur, get_graph_token


def _parse(value: str) -> datetime:
    return ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


class MicrosoftCalendarProvider:
    """Le contexte porte l'utilisateur: chaque requete part avec le jeton de son proprietaire."""

    name = "microsoft_graph"

    def __init__(self, contexte: ContexteUtilisateur) -> None:
        self._contexte = contexte

    async def _headers(self) -> dict[str, str]:
        jeton = await get_graph_token(self._contexte)
        return {"Authorization": f"Bearer {jeton}", "Prefer": 'outlook.timezone="UTC"'}

    async def list_events(self, user_id: str, start: datetime, end: datetime) -> list[CalendarEventDTO]:
        params = {
            "startDateTime": ensure_utc(start).isoformat(),
            "endDateTime": ensure_utc(end).isoformat(),
            "$orderby": "start/dateTime",
            "$top": "50",
        }
        try:
            async with client_http() as http:
                response = await http.get(f"{GRAPH_ROOT}/me/calendarView", headers=await self._headers(), params=params)
        except httpx.HTTPError as exc:
            raise echec_reseau("Microsoft Graph", exc) from exc

        if response.status_code != 200:
            raise ProviderFailure(f"Microsoft Graph a refuse la lecture du calendrier ({response.status_code}).")
        return [
            CalendarEventDTO(
                id=item["id"],
                title=item.get("subject", "(sans titre)"),
                start_at=_parse(item["start"]["dateTime"]),
                end_at=_parse(item["end"]["dateTime"]),
                location=(item.get("location") or {}).get("displayName"),
                description=(item.get("bodyPreview") or None),
            )
            for item in lire_json("Microsoft Graph", response).get("value", [])
        ]

    async def create_event(self, user_id: str, event: CalendarEventDTO) -> CalendarEventDTO:
        payload = {
            "subject": event.title,
            "start": {"dateTime": ensure_utc(event.start_at).isoformat(), "timeZone": "UTC"},
            "end": {"dateTime": ensure_utc(event.end_at).isoformat(), "timeZone": "UTC"},
        }
        if event.location:
            payload["location"] = {"displayName": event.location}
        if event.description:
            payload["body"] = {"contentType": "Text", "content": event.description}
        try:
            async with client_http() as http:
                response = await http.post(f"{GRAPH_ROOT}/me/events", headers=await self._headers(), json=payload)
        except httpx.HTTPError as exc:
            raise echec_reseau("Microsoft Graph", exc) from exc

        if response.status_code not in (200, 201):
            raise ProviderFailure(f"Microsoft Graph a refuse la creation ({response.status_code}).")
        item = lire_json("Microsoft Graph", response)
        return CalendarEventDTO(item["id"], event.title, event.start_at, event.end_at,
                                event.location, event.description)

    async def update_event(self, user_id: str, event_id: str, changes: dict) -> CalendarEventDTO:
        payload: dict = {}
        if changes.get("title"):
            payload["subject"] = changes["title"]
        if changes.get("start_at"):
            payload["start"] = {"dateTime": ensure_utc(changes["start_at"]).isoformat(), "timeZone": "UTC"}
        if changes.get("end_at"):
            payload["end"] = {"dateTime": ensure_utc(changes["end_at"]).isoformat(), "timeZone": "UTC"}
        try:
            async with client_http() as http:
                response = await http.patch(
                    f"{GRAPH_ROOT}/me/events/{event_id}", headers=await self._headers(), json=payload
                )
        except httpx.HTTPError as exc:
            raise echec_reseau("Microsoft Graph", exc) from exc

        if response.status_code != 200:
            raise ProviderFailure(f"Microsoft Graph a refuse la modification ({response.status_code}).")
        item = lire_json("Microsoft Graph", response)
        return CalendarEventDTO(item["id"], item.get("subject", ""), _parse(item["start"]["dateTime"]),
                                _parse(item["end"]["dateTime"]), None, None)

    async def delete_event(self, user_id: str, event_id: str) -> None:
        try:
            async with client_http() as http:
                response = await http.delete(f"{GRAPH_ROOT}/me/events/{event_id}", headers=await self._headers())
        except httpx.HTTPError as exc:
            raise echec_reseau("Microsoft Graph", exc) from exc

        if response.status_code not in (200, 204):
            raise ProviderFailure(f"Microsoft Graph a refuse la suppression ({response.status_code}).")
