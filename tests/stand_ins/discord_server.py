"""A Discord of our own on this computer: signing in, one server with a voice channel, and a call that is end-to-end encrypted the way
Discord's are, with a friend in it who talks. discord.py and davey are the real ones, so what is tried is all that Jarvis adds to them.

The messages that change the call's keys (MLS, RFC 9420) are signed here as Discord's own server signs them."""
from __future__ import annotations

import asyncio
import json
import socket
import struct
import threading
import time

import davey
import nacl.secret
import numpy as np
from aiohttp import WSMsgType, web
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

KEY = "MTAwMDAwMDAwMDAwMDAwMDAx.GaBcDe." + "x" * 38
BOT, OWNER, FRIEND, LATER = 100000000000000001, 200000000000000002, 300000000000000003, 400000000000000004
GUILD, CHANNEL = 500000000000000005, 600000000000000006
MODE = "aead_xchacha20_poly1305_rtpsize"
SECRET = bytes(range(32))


def _v(b: bytes) -> bytes:
    return (bytes([len(b)]) if len(b) < 64 else struct.pack(">H", len(b) | 0x4000)) + b


def _json(what, status: int = 200) -> web.Response:
    return web.Response(body=json.dumps(what).encode(), status=status, headers={"Content-Type": "application/json"})  # discord.py wants it without a charset


class Keys:
    """Discord's part in the call's keys."""

    def __init__(self):
        self._key = ec.generate_private_key(ec.SECP256R1())
        public = self._key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.package = _v(public) + struct.pack(">H", 1) + _v(b"server")

    def add(self, key_package: bytes, epoch: int) -> bytes:
        """Proposes that someone comes in."""
        content = (_v(struct.pack(">Q", CHANNEL)) + struct.pack(">Q", epoch) + b"\x02" + struct.pack(">I", 0) + _v(b"") + b"\x02" + struct.pack(">H", 1) + key_package)
        signed = _v(b"MLS 1.0 FramedContentTBS") + _v(struct.pack(">HH", 1, 1) + content)
        return _v(struct.pack(">HH", 1, 1) + content + _v(self._key.sign(signed, ec.ECDSA(hashes.SHA256()))))


def _user(who: int, name: str, bot: bool = False) -> dict:
    return {"id": str(who), "username": name, "discriminator": "0", "global_name": name, "avatar": None, "bot": bot}


class Discord:
    def __init__(self, monkeypatch, owner_there: bool = True, may: int = 1 << 10 | 1 << 20 | 1 << 21, encrypted: bool = True, guilds: bool = True):
        import discord

        self.owner_there, self.may, self.encrypted, self.guilds = owner_there, may, encrypted, guilds
        self.keys = Keys()
        self.friend = davey.DaveSession(1, FRIEND, CHANNEL)
        self.friend.get_serialized_key_package()
        self.friend.set_external_sender(self.keys.package)
        self.later = None
        self.heard: list[bytes] = []       # what the friend hears of him
        self.in_call = False
        self.ready = threading.Event()     # the keys are settled
        self.identified: dict = {}
        self._numbers, self._seq, self._to = {}, 0, None
        self._voice = self._gate = None
        self._up = threading.Event()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self._run, daemon=True).start()
        self._up.wait(10)
        monkeypatch.setattr(discord.http.Route, "BASE", f"http://127.0.0.1:{self.port}/api/v10")
        monkeypatch.setattr(discord.gateway.DiscordWebSocket, "DEFAULT_GATEWAY", discord.gateway.yarl.URL(f"ws://127.0.0.1:{self.port}/gate"))
        real = discord.http.HTTPClient.ws_connect

        async def connect(http, url, *, compress=0):
            return await real(http, str(url).replace("wss://", "ws://"), compress=0)
        monkeypatch.setattr(discord.http.HTTPClient, "ws_connect", connect)

    def _run(self):
        asyncio.set_event_loop(self.loop)

        async def up():
            app = web.Application()
            app.router.add_get("/gate{x:.*}", self._gateway)
            app.router.add_get("/", self._call)
            app.router.add_get("/api/v10/{path:.*}", self._rest)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            self.port = site._server.sockets[0].getsockname()[1]
            self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp.bind(("127.0.0.1", 0))
            threading.Thread(target=self._sounds, daemon=True).start()
            self._up.set()
        self.loop.create_task(up())
        self.loop.run_forever()

    def close(self):
        self.udp.close()
        self.loop.call_soon_threadsafe(self.loop.stop)

    # ---------- signing in ----------
    async def _rest(self, request):
        if request.headers.get("Authorization") != f"Bot {KEY}":
            return _json({"message": "401: Unauthorized", "code": 0}, status=401)
        path = request.match_info["path"]
        if path == "users/@me":
            return _json(_user(BOT, "Jarvis", True))
        if path == "users/@me/guilds":
            return _json([{"id": str(GUILD), "name": "Friends", "icon": None, "owner": False, "permissions": "0", "features": []}] if self.guilds else [])
        return _json({"id": str(BOT), "name": "Jarvis", "icon": None, "description": "", "bot_public": True, "bot_require_code_grant": False,
                                  "owner": _user(OWNER, "owner"), "team": None, "verify_key": "", "flags": 0, "rpc_origins": []})

    def _state(self, who: int, channel=CHANNEL, **more) -> dict:
        return {"guild_id": str(GUILD), "channel_id": channel and str(channel), "user_id": str(who), "session_id": f"s{who}", "deaf": False, "mute": False, "self_deaf": False,
                "self_mute": False, "self_video": False, "suppress": False, "request_to_speak_timestamp": None, "member": self._member(who), **more}

    @staticmethod
    def _member(who: int) -> dict:
        return {"user": _user(who, {BOT: "Jarvis", OWNER: "owner", FRIEND: "friend"}.get(who, "later"), who == BOT), "roles": [], "joined_at": "2026-01-01T00:00:00+00:00", "deaf": False, "mute": False, "flags": 0}

    async def _gateway(self, request):
        ws = self._gate = web.WebSocketResponse()
        await ws.prepare(request)
        n = [0]

        async def send(kind: str, d: dict):
            n[0] += 1
            await ws.send_json({"op": 0, "t": kind, "s": n[0], "d": d})
        self._event = send
        await ws.send_json({"op": 10, "d": {"heartbeat_interval": 40000}})
        async for msg in ws:
            if msg.type is not WSMsgType.TEXT:
                break
            m = json.loads(msg.data)
            if m["op"] == 2:
                self.identified = m["d"]
                await send("READY", {"v": 10, "user": _user(BOT, "Jarvis", True), "guilds": [{"id": str(GUILD), "unavailable": True}], "session_id": "x",
                                     "resume_gateway_url": f"ws://127.0.0.1:{self.port}/gate", "application": {"id": str(BOT), "flags": 0}})
                there = [FRIEND] + [OWNER] * self.owner_there
                await send("GUILD_CREATE", {
                    "id": str(GUILD), "name": "Friends", "owner_id": str(OWNER), "roles": [{"id": str(GUILD), "name": "@everyone", "permissions": str(self.may), "position": 0, "color": 0,
                    "hoist": False, "managed": False, "mentionable": False}], "emojis": [], "features": [], "member_count": 4, "members": [self._member(w) for w in (BOT, OWNER, FRIEND)],
                    "channels": [{"id": str(CHANNEL), "type": 2, "name": "Lounge", "position": 0, "bitrate": 64000, "user_limit": 0, "permission_overwrites": []}],
                    "voice_states": [self._state(w) for w in there], "threads": [], "presences": [], "stage_instances": [], "guild_scheduled_events": [], "soundboard_sounds": []})
            elif m["op"] == 4:
                channel = m["d"]["channel_id"]
                self.in_call = channel is not None
                await send("VOICE_STATE_UPDATE", self._state(BOT, channel and int(channel)))
                if channel:
                    await send("VOICE_SERVER_UPDATE", {"token": "voice", "guild_id": str(GUILD), "endpoint": f"127.0.0.1:{self.port}"})
            elif m["op"] == 1:
                await ws.send_json({"op": 11})
        return ws

    def moves(self, who: int, channel=CHANNEL, **more):
        """Someone comes, goes, or deafens themselves."""
        asyncio.run_coroutine_threadsafe(self._event("VOICE_STATE_UPDATE", self._state(who, channel, **more)), self.loop).result(5)

    # ---------- the call ----------
    async def _call(self, request):
        ws = self._voice = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"op": 8, "d": {"heartbeat_interval": 5000}})
        async for msg in ws:
            if msg.type is WSMsgType.BINARY:
                if msg.data[0] == 26 and self.encrypted:
                    made = self.friend.process_proposals(davey.ProposalsOperationType.append, self.keys.add(msg.data[1:], 0), [FRIEND, BOT])
                    self.friend.process_commit(made.commit)
                    await self._bytes(30, struct.pack(">H", 7) + made.welcome)
            elif msg.type is WSMsgType.TEXT:
                m = json.loads(msg.data)
                if m["op"] == 0:
                    self.offered = m["d"].get("max_dave_protocol_version")
                    await ws.send_json({"op": 2, "d": {"ssrc": 1, "ip": "127.0.0.1", "port": self.udp.getsockname()[1], "modes": ["aead_aes256_gcm_rtpsize", MODE]}})
                elif m["op"] == 1:
                    await ws.send_json({"op": 4, "d": {"mode": MODE, "secret_key": list(SECRET), "dave_protocol_version": int(self.encrypted)}})
                    if self.encrypted:
                        await self._bytes(25, self.keys.package)
                    await ws.send_json({"op": 11, "d": {"user_ids": [str(FRIEND)]}})
                    if not self.encrypted:
                        self.ready.set()
                elif m["op"] == 3:
                    await ws.send_json({"op": 6, "d": m["d"]})
                elif m["op"] == 23:
                    await ws.send_json({"op": 22, "d": {"transition_id": m["d"]["transition_id"]}})
                    self.ready.set()
        return ws

    async def _bytes(self, op: int, data: bytes):
        self._seq += 1
        await self._voice.send_bytes(struct.pack(">HB", self._seq, op) + data)

    def one_more(self):
        """Another friend comes into the call, so that everyone's keys change."""
        self.moves(LATER)
        self.later = davey.DaveSession(1, LATER, CHANNEL)
        package = self.later.get_serialized_key_package()
        self.later.set_external_sender(self.keys.package)
        proposal = self.keys.add(package, self.friend.epoch)
        self.ready.clear()

        async def tell():
            await self._bytes(27, b"\0" + proposal)
            made = self.friend.process_proposals(davey.ProposalsOperationType.append, proposal, [FRIEND, BOT, LATER])
            self.friend.process_commit(made.commit)
            self.later.process_welcome(made.welcome)
            await self._bytes(29, struct.pack(">H", 8) + made.commit)
        asyncio.run_coroutine_threadsafe(tell(), self.loop).result(5)
        assert self.ready.wait(5)

    def _sounds(self):
        while True:
            try:
                data, where = self.udp.recvfrom(4096)
            except OSError:
                return
            if len(data) == 74 and data[1] == 1:
                self._to = where
                self.udp.sendto(struct.pack(">HHI", 2, 70, 1) + where[0].encode().ljust(64, b"\0") + struct.pack(">H", where[1]), where)
            elif data[0] == 0x80:
                plain = nacl.secret.Aead(SECRET).decrypt(data[12:-4], data[:12], data[-4:] + bytes(20))
                if self.encrypted and plain != b"\xf8\xff\xfe":
                    plain = self.friend.decrypt(BOT, davey.MediaType.audio, plain)
                self.heard.append(plain)

    def talks(self, packets, who: int = FRIEND, pace: float = 0.02, known: bool = True, locked: bool = True):
        """Someone says something, given as Opus."""
        mark = {FRIEND: 77, OWNER: 88, LATER: 99}[who]
        if known:
            asyncio.run_coroutine_threadsafe(self._voice.send_json({"op": 5, "d": {"speaking": 1, "ssrc": mark, "user_id": str(who)}}), self.loop).result(5)
            time.sleep(0.05)
        box, session = nacl.secret.Aead(SECRET), {FRIEND: self.friend, LATER: self.later}.get(who)
        for i, packet in enumerate(packets):
            n = self._numbers[who] = self._numbers.get(who, 65530) + 1 & 0xFFFF  # it soon goes round
            sound = session.encrypt_opus(packet) if session and self.encrypted and locked else packet
            head, body = bytes([0x90, 0x78]) + struct.pack(">HIIHH", n, i * 960, mark, 0xBEDE, 2), b"12345678" + sound
            if i % 3 == 0:  # and some are filled up at the end
                head, body = bytes([0xB0]) + head[1:], body + b"\0\0\3"
            nonce = struct.pack(">I", i)
            self.udp.sendto(head + box.encrypt(body, head, nonce + bytes(20)).ciphertext + nonce, self._to)
            time.sleep(pace)


def tone(hertz: float, seconds: float, rate: int = 24000) -> np.ndarray:
    return (0.5 * np.sin(2 * np.pi * hertz * np.arange(int(rate * seconds)) / rate)).astype(np.float32)
