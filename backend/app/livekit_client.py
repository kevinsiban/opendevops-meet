"""Accès au serveur LiveKit : jetons, salons, modération.

Les tests remplacent `get_livekit()` par un faux client (voir tests/conftest.py).
"""

from __future__ import annotations

from datetime import timedelta

from livekit import api

from .config import get_settings
from .db import Room

AUDIO_VIDEO = ["camera", "microphone"]
ALL_SOURCES = ["camera", "microphone", "screen_share", "screen_share_audio"]


def make_token(room: Room, identity: str, name: str, *, admin: bool, ttl_hours: int = 6) -> str:
    s = get_settings()
    sources = ALL_SOURCES if (admin or room.partage_ecran_tous) else AUDIO_VIDEO
    # Mode cours : un apprenant entre sans pouvoir publier ; le formateur lui donne la parole
    # (micro, ou micro et caméra) depuis la session. La discussion et la main levée restent possibles.
    publier = admin or not room.mode_cours
    grants = api.VideoGrants(
        room_join=True,
        room=room.lk_room,
        room_admin=admin,
        can_publish=publier,
        can_subscribe=True,
        can_publish_data=True,
        can_publish_sources=sources,
        can_update_own_metadata=True,  # attribut « main » : lever / baisser la main
    )
    return (api.AccessToken(s.livekit_api_key, s.livekit_api_secret)
            .with_identity(identity)
            .with_name(name)
            .with_metadata("organisateur" if admin else "participant")
            .with_ttl(timedelta(hours=ttl_hours))
            .with_grants(grants)
            .to_jwt())


class LiveKit:
    """Petite couche au-dessus de l'API serveur de LiveKit."""

    def _api(self) -> api.LiveKitAPI:
        s = get_settings()
        return api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret)

    async def create_room(self, room: Room) -> None:
        async with self._api() as lk:
            await lk.room.create_room(api.CreateRoomRequest(
                name=room.lk_room, empty_timeout=300, max_participants=room.max_participants))

    async def delete_room(self, room: Room) -> None:
        async with self._api() as lk:
            try:
                await lk.room.delete_room(api.DeleteRoomRequest(room=room.lk_room))
            except api.TwirpError:
                pass  # déjà fermé

    async def list_participants(self, room: Room) -> list[dict]:
        async with self._api() as lk:
            try:
                res = await lk.room.list_participants(api.ListParticipantsRequest(room=room.lk_room))
            except api.TwirpError:
                return []
            return [{"identity": p.identity, "nom": p.name, "arrivee": p.joined_at, "metadata": p.metadata,
                     "attributes": dict(p.attributes)} for p in res.participants]

    async def active_rooms(self) -> dict[str, int]:
        async with self._api() as lk:
            res = await lk.room.list_rooms(api.ListRoomsRequest())
            return {r.name: r.num_participants for r in res.rooms}

    async def remove_participant(self, room: Room, identity: str) -> None:
        async with self._api() as lk:
            await lk.room.remove_participant(api.RoomParticipantIdentity(room=room.lk_room, identity=identity))

    async def mute_microphone(self, room: Room, identity: str) -> bool:
        async with self._api() as lk:
            p = await lk.room.get_participant(api.RoomParticipantIdentity(room=room.lk_room, identity=identity))
            done = False
            for t in p.tracks:
                if t.source == api.TrackSource.MICROPHONE and not t.muted:
                    await lk.room.mute_published_track(api.MuteRoomTrackRequest(
                        room=room.lk_room, identity=identity, track_sid=t.sid, muted=True))
                    done = True
            return done

    async def lower_hand(self, room: Room, identity: str) -> None:
        async with self._api() as lk:
            await lk.room.update_participant(api.UpdateParticipantRequest(
                room=room.lk_room, identity=identity, attributes={"main": ""}))

    async def set_screen_share(self, room: Room, identity: str, allow: bool) -> None:
        """Autorise ou retire le partage d'écran d'un participant, sans toucher au reste de ses droits."""
        T = api.TrackSource
        sources = [T.CAMERA, T.MICROPHONE] + ([T.SCREEN_SHARE, T.SCREEN_SHARE_AUDIO] if allow else [])
        async with self._api() as lk:
            await lk.room.update_participant(api.UpdateParticipantRequest(
                room=room.lk_room, identity=identity,
                permission=api.ParticipantPermission(can_subscribe=True, can_publish=True, can_publish_data=True,
                                                     can_update_metadata=True, can_publish_sources=sources)))

    async def set_publish(self, room: Room, identity: str, sources: list[str] | None,
                          attributes: dict[str, str] | None = None) -> None:
        """Droits de publication d'un participant : sources (« camera », « microphone »…) ou None
        pour ne rien publier. Quand un droit est retiré, LiveKit dépublie les pistes concernées."""
        names = {"camera": api.TrackSource.CAMERA, "microphone": api.TrackSource.MICROPHONE,
                 "screen_share": api.TrackSource.SCREEN_SHARE, "screen_share_audio": api.TrackSource.SCREEN_SHARE_AUDIO}
        perm = api.ParticipantPermission(can_subscribe=True, can_publish=bool(sources), can_publish_data=True,
                                         can_update_metadata=True,
                                         can_publish_sources=[names[x] for x in (sources or [])])
        async with self._api() as lk:
            await lk.room.update_participant(api.UpdateParticipantRequest(
                room=room.lk_room, identity=identity, permission=perm, attributes=attributes or {}))

    def verify_token(self, token: str):
        s = get_settings()
        return api.TokenVerifier(s.livekit_api_key, s.livekit_api_secret).verify(token)

    async def start_recording(self, room: Room) -> str:
        s = get_settings()
        out = s.recordings.dossier_egress.rstrip("/")
        async with self._api() as lk:
            info = await lk.egress.start_room_composite_egress(api.RoomCompositeEgressRequest(
                room_name=room.lk_room, layout="grid",
                file_outputs=[api.EncodedFileOutput(file_type=api.EncodedFileType.MP4,
                                                    filepath=f"{out}/{room.lk_room}-{{time}}.mp4")]))
            return info.egress_id

    async def stop_recording(self, egress_id: str) -> None:
        async with self._api() as lk:
            try:
                await lk.egress.stop_egress(api.StopEgressRequest(egress_id=egress_id))
            except api.TwirpError:
                pass  # déjà arrêté

    def verify_webhook(self, body: str, auth: str):
        s = get_settings()
        receiver = api.WebhookReceiver(api.TokenVerifier(s.livekit_api_key, s.livekit_api_secret))
        return receiver.receive(body, auth)


_client: LiveKit | None = None


def get_livekit() -> LiveKit:
    global _client
    if _client is None:
        _client = LiveKit()
    return _client
