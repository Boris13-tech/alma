"""Calendrier Google (Calendar API v3, calendrier primary)."""
from __future__ import annotations

from datetime import datetime

import httpx

from app.core.errors import ProviderFailure
from app.core.time import ensure_utc
from app.providers.calendar.base import CalendarEventDTO
from app.providers.http import client_http, echec_reseau, lire_json
from app.providers.user_tokens import ContexteUtilisateur, get_google_token

API_ROOT = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


def _parse(node: dict) -> datetime:
    value = node.get("dateTime") or f"{node['date']}T00:00:00+00:00"
    return ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


class GoogleCalendarProvider:
    """Le contexte porte l'utilisateur: chaque requete part avec le jeton de son proprietaire."""

    name = "google"

    def __init__(self, contexte: ContexteUtilisateur) -> None:
        self._contexte = contexte

    async def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {await get_google_token(self._contexte)}"}

    async def list_events(self, user_id: str, start: datetime, end: datetime) -> list[CalendarEventDTO]:
        params = {
            "timeMin": ensure_utc(start).isoformat(),
            "timeMax": ensure_utc(end).isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": "50",
        }
        try:
            async with client_http() as http:
                response = await http.get(API_ROOT, headers=await self._headers(), params=params)
        except httpx.HTTPError as exc:
            raise echec_reseau("Google Calendar", exc) from exc

        if response.status_code != 200:
            raise ProviderFailure(f"Google Calendar a refuse la lecture ({response.status_code}).")
        return [
            CalendarEventDTO(
                id=item["id"],
                title=item.get("summary", "(sans titre)"),
                start_at=_parse(item["start"]),
                end_at=_parse(item["end"]),
                location=item.get("location"),
                description=item.get("description"),
            )
            for item in lire_json("Google Calendar", response).get("items", [])
        ]

    async def create_event(self, user_id: str, event: CalendarEventDTO) -> CalendarEventDTO:
        payload = {
            "summary": event.title,
            "start": {"dateTime": ensure_utc(event.start_at).isoformat()},
            "end": {"dateTime": ensure_utc(event.end_at).isoformat()},
            "location": event.location,
            "description": event.description,
        }
        try:
            async with client_http() as http:
                response = await http.post(API_ROOT, headers=await self._headers(), json=payload)
        except httpx.HTTPError as exc:
            raise echec_reseau("Google Calendar", exc) from exc

        if response.status_code not in (200, 201):
            raise ProviderFailure(f"Google Calendar a refuse la creation ({response.status_code}).")
        identifiant = lire_json("Google Calendar", response).get("id")
        if not identifiant:
            # Sans identifiant, l'evenement serait introuvable ensuite: mieux vaut le dire.
            raise ProviderFailure("Google Calendar n'a pas renvoye d'identifiant pour l'evenement cree.")
        return CalendarEventDTO(identifiant, event.title, event.start_at, event.end_at,
                                event.location, event.description)

    async def update_event(self, user_id: str, event_id: str, changes: dict) -> CalendarEventDTO:
        payload: dict = {}
        if changes.get("title"):
            payload["summary"] = changes["title"]
        if changes.get("start_at"):
            payload["start"] = {"dateTime": ensure_utc(changes["start_at"]).isoformat()}
        if changes.get("end_at"):
            payload["end"] = {"dateTime": ensure_utc(changes["end_at"]).isoformat()}
        try:
            async with client_http() as http:
                response = await http.patch(f"{API_ROOT}/{event_id}", headers=await self._headers(), json=payload)
        except httpx.HTTPError as exc:
            raise echec_reseau("Google Calendar", exc) from exc

        if response.status_code != 200:
            raise ProviderFailure(f"Google Calendar a refuse la modification ({response.status_code}).")
        item = lire_json("Google Calendar", response)
        return CalendarEventDTO(item["id"], item.get("summary", ""), _parse(item["start"]), _parse(item["end"]),
                                item.get("location"), item.get("description"))

    async def delete_event(self, user_id: str, event_id: str) -> None:
        try:
            async with client_http() as http:
                response = await http.delete(f"{API_ROOT}/{event_id}", headers=await self._headers())
        except httpx.HTTPError as exc:
            raise echec_reseau("Google Calendar", exc) from exc

        if response.status_code not in (200, 204):
            raise ProviderFailure(f"Google Calendar a refuse la suppression ({response.status_code}).")
