"""The line into a Discord voice channel, for discord_call.py: who is there, what each of them says, and his voice back.

He comes in as a bot of the user's own, which is the way Discord has for programs. It is never the user's account: Discord bans those
that a program works.

- discord.py does the signing in, the connection and the sending. It has nothing for hearing, so that is here (Ears): each packet is
  unlocked twice, first as it was locked for the way, and then as the person who spoke locked it, since every call on Discord is
  end-to-end encrypted (DAVE).
- davey does that second one. It has to stay below 0.2: from there on it wants to be told of each change of keys in two more steps,
  which discord.py 2.7 doesn't know of, and then he would neither hear nor be heard.
- The sound of anyone he hasn't been told to heed is dropped before it is unlocked. Nothing heard here is written anywhere.
- Bots can only come into the voice channels of a server. Discord has no way into a private call or a group's for them.
"""
from __future__ import annotations

import asyncio
import queue
import struct
import threading
import time
from collections import deque
from dataclasses import dataclass

import numpy as np

RATE, FRAME = 16000, 1280     # what his ears take: 80 ms at a time (voice_in.py)
OUT_RATE, OUT_FRAME = 48000, 960  # what Discord takes: 20 ms at a time
SILENCE = b"\xf8\xff\xfe"
LATE = 0.24                   # seconds without a packet, and someone has stopped talking
BEHIND = 25                   # frames someone may be ahead of the clock, before the oldest go
OPENS = 25.0                  # seconds for Discord to let him in
LOST = 40.0                   # seconds the connection may be gone before he gives up. It mends itself after a hiccup


class DiscordError(Exception):
    """kind: missing (no discord.py here), key (Discord doesn't know it), offline, server (in none), where (the user is in no channel he
    can see), refused (he may not come in), voice (it wouldn't connect)."""

    def __init__(self, kind: str, why: str = ""):
        super().__init__(why or kind)
        self.kind = kind


@dataclass(frozen=True)
class App:
    """The user's bot."""
    name: str
    owner: int      # whose it is: the user's own number on Discord
    invite: str     # where it is let into a server
    servers: int


@dataclass(frozen=True)
class Person:
    id: int
    owner: bool = False
    hears: bool = True  # not deafened


def _discord():
    try:
        import discord
        import nacl.secret  # noqa: F401
        from discord import voice_state

        if not voice_state.has_dave:
            raise ImportError("davey isn't here")
        return discord
    except ImportError as e:
        raise DiscordError("missing", str(e)) from None


async def _app(discord, client) -> App:
    info = await client.application_info()
    may = discord.Permissions(view_channel=True, connect=True, speak=True)
    servers = [g async for g in client.fetch_guilds(limit=100)]
    return App(info.name, info.team.owner_id if info.team and info.team.owner_id else info.owner.id,
               discord.utils.oauth_url(info.id, permissions=may, scopes=("bot",)), len(servers))


def _kind(discord, e: BaseException) -> str:
    return ("key" if isinstance(e, discord.LoginFailure) or getattr(e, "status", 0) == 401 else "refused" if isinstance(e, discord.Forbidden) else
            "offline" if isinstance(e, (OSError, asyncio.TimeoutError, discord.HTTPException, discord.GatewayNotFound)) else "voice")


def look_up(key: str) -> App:
    """Whose bot this key is for, and where to let it in."""
    discord = _discord()

    async def ask():
        async with discord.Client(intents=discord.Intents.none()) as client:
            await client.login(key)
            return await _app(discord, client)
    try:
        return asyncio.run(asyncio.wait_for(ask(), OPENS))
    except Exception as e:
        raise DiscordError(_kind(discord, e), e.__class__.__name__) from None


# ---------- hearing ----------
class Ears:
    """What comes in over the line, put into words' worth of sound for each person."""

    def __init__(self, heed=lambda who: True, clock=time.monotonic):
        """heed(who): whether that person may be listened to."""
        self.heed, self.clock = heed, clock
        self.voices: dict[int, int] = {}      # the number each one's sound is marked with, and whose it is
        self.spoke_at = -1e9                  # when anybody last made a sound, also those who aren't heeded
        self.owner = 0                        # the user's own number
        self.others_at = -1e9                 # when anybody but the user last did, or somebody who isn't known yet
        self.lost = 0                         # packets that couldn't be unlocked. For the log
        self.got = 0
        self._box = (None, None)
        self._people: dict[int, _Voice] = {}
        self._lock = threading.Lock()

    async def told(self, _ws, msg: dict):
        """What the server says about who is who."""
        op, d = msg.get("op"), msg.get("d") or {}
        if op in (5, 12) and d.get("user_id") and (d.get("ssrc") or d.get("audio_ssrc")):
            self.voices[int(d.get("ssrc") or d["audio_ssrc"])] = int(d["user_id"])
        elif op == 13 and d.get("user_id"):
            self.forget(int(d["user_id"]))

    def forget(self, who: int):
        for mark in [m for m, w in list(self.voices.items()) if w == who]:
            self.voices.pop(mark, None)
        with self._lock:
            self._people.pop(who, None)

    def packet(self, data: bytes, state):
        """state: discord.py's VoiceConnectionState, which has the keys."""
        if len(data) < 32 or data[0] >> 6 != 2 or data[1] & 0x7F != 0x78:
            return  # not sound: a report, or the answer to where we are
        self.spoke_at = self.clock()  # whoever it is, and whether or not it can be made out: it may come out of the speakers here
        who = self.voices.get(struct.unpack_from(">I", data, 8)[0])
        if who is None or who != self.owner:
            self.others_at = self.spoke_at
        if who is None or not self.heed(who):
            return
        try:
            sound = self._unlock(data, who, state)
        except Exception:  # the keys change whenever someone comes or goes, and a few packets fall in between
            self.lost += 1
            return
        if not sound or sound == SILENCE:
            return
        with self._lock:
            voice = self._people.get(who)
            if voice is None:
                voice = self._people[who] = _Voice()
            self.got += voice.add(struct.unpack_from(">H", data, 2)[0], sound, self.clock())

    def _unlock(self, data: bytes, who: int, state) -> bytes | None:
        import nacl.secret

        key = bytes(state.secret_key)
        if self._box[0] != key:
            self._box = (key, nacl.secret.Aead(key))
        head, more = 12 + 4 * (data[0] & 0x0F), 0
        if data[0] & 0x10:  # an extension: its first four bytes are open, and the rest of it is locked with the sound
            head += 4
            more = 4 * struct.unpack_from(">H", data, head - 2)[0]
        plain = self._box[1].decrypt(data[head:-4], data[:head], data[-4:] + bytes(20))[more:]
        if data[0] & 0x20 and plain:
            plain = plain[:-plain[-1]]
        if plain == SILENCE or not state.dave_protocol_version:
            return plain
        import davey

        return state.dave_session.decrypt(who, davey.MediaType.audio, plain) if state.dave_session else None

    def frames(self) -> list[tuple[int, np.ndarray]]:
        """The next 80 ms of each: silence for whoever has stopped talking. For whoever is still at it, nothing until it is there."""
        now, out = self.clock(), []
        with self._lock:
            for who, voice in list(self._people.items()):
                if not self.heed(who):
                    del self._people[who]
                    continue
                frame = voice.take(now)
                if frame is not None:
                    out.append((who, frame))
        return out

    def talking(self, within: float) -> bool:
        """Whether anyone in the call has just made a sound."""
        return self.clock() - self.spoke_at < within

    def others(self, within: float) -> bool:
        """The same for anyone but the user."""
        return self.clock() - self.others_at < within


class _Voice:
    """One person's sound, unpacked."""

    def __init__(self):
        import av

        self._decoder = av.CodecContext.create("libopus", "r")
        self._decoder.sample_rate, self._decoder.layout, self._decoder.format = OUT_RATE, "stereo", "s16"
        self._to = av.AudioResampler(format="s16", layout="mono", rate=RATE)
        self._last: int | None = None
        self._have: deque[np.ndarray] = deque()
        self._n = 0
        self._at = 0.0

    def add(self, number: int, sound: bytes, now: float) -> bool:
        import av

        if self._last is not None and 0 < (self._last - number + 1) & 0xFFFF < 1000:
            return False  # one that comes twice, or too late to put in its place
        self._last, self._at = number, now
        try:
            for frame in self._decoder.decode(av.Packet(sound)):
                for small in self._to.resample(frame):
                    piece = small.to_ndarray().reshape(-1).astype(np.int16)
                    self._have.append(piece)
                    self._n += len(piece)
        except av.FFmpegError:
            return False
        return True

    def take(self, now: float) -> np.ndarray | None:
        if self._n < FRAME and now - self._at < LATE:
            return None
        while self._n > BEHIND * FRAME:
            self._n -= len(self._have.popleft())
        pieces, n = [], 0
        while self._have and n < FRAME:
            pieces.append(self._have.popleft())
            n += len(pieces[-1])
        self._n -= n
        if n > FRAME:
            rest = pieces[-1][FRAME - n:]
            pieces[-1] = pieces[-1][:FRAME - n]
            self._have.appendleft(rest)
            self._n += len(rest)
        got = np.concatenate(pieces) if pieces else np.zeros(0, np.int16)
        return got if len(got) == FRAME else np.concatenate([got, np.zeros(FRAME - len(got), np.int16)])


# ---------- speaking ----------
class Mouth:
    """His voice as Discord takes it. What isn't made yet is silence, so that he needn't have the whole answer to begin."""

    def __init__(self, rate: int):
        import av

        self._from = rate
        self._to = av.AudioResampler(format="s16", layout="stereo", rate=OUT_RATE, frame_size=OUT_FRAME)
        self._encoder = av.CodecContext.create("libopus", "w")
        self._encoder.sample_rate, self._encoder.layout, self._encoder.format, self._encoder.bit_rate = OUT_RATE, "stereo", "s16", 64000
        self._ready: queue.Queue[bytes] = queue.Queue()
        self.ended = self.cut = False
        self.played = 0

    def add(self, audio: np.ndarray):
        import av

        sound = (np.clip(np.ravel(audio), -1, 1) * 32767).astype(np.int16)
        frame = av.AudioFrame.from_ndarray(np.repeat(sound, 2).reshape(1, -1), format="s16", layout="stereo")
        frame.sample_rate = self._from
        self._encode(self._to.resample(frame))

    def end(self):
        try:
            self._encode(self._to.resample(None))
            for packet in self._encoder.encode(None):
                self._ready.put(bytes(packet))
        finally:
            self.ended = True

    def _encode(self, frames):
        for frame in frames:
            frame.pts = None
            for packet in self._encoder.encode(frame):
                self._ready.put(bytes(packet))

    # what discord.py asks of a source
    def read(self) -> bytes:
        if self.cut:
            return b""
        try:
            packet = self._ready.get_nowait()
            self.played += 1
            return packet
        except queue.Empty:
            return b"" if self.ended else SILENCE


# ---------- the line ----------
class Line:
    """One call, from joining until leaving. discord.py runs in a thread of its own; everything here may be called from any other."""

    def __init__(self, key: str, heed=lambda who: True):
        self.ears = Ears(heed)
        self.owner = 0
        self.place = ""               # the channel's name, for the user alone
        self.closed = False
        self._key = key
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client = self._voice = None
        self._gone_since: float | None = None

    # ---------- in and out ----------
    def open(self):
        """Go where the user is. Returns once he can be heard there, or raises DiscordError."""
        discord = _discord()
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._run, name="discord", daemon=True).start()
        try:
            asyncio.run_coroutine_threadsafe(asyncio.wait_for(self._open(discord), 2 * OPENS), self._loop).result(2 * OPENS + 5)
        except BaseException as e:
            self.close()
            if isinstance(e, DiscordError) or not isinstance(e, Exception):
                raise
            raise DiscordError(_kind(discord, e), e.__class__.__name__) from None

    def _run(self):
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_forever()
        finally:
            self._loop.close()

    async def _open(self, discord):
        intents = discord.Intents.none()
        intents.guilds = intents.voice_states = True  # who is in which channel, and nothing anyone writes
        client = self._client = discord.Client(intents=intents, max_messages=None, activity=discord.Activity(type=discord.ActivityType.listening, name="this call"))
        await client.login(self._key)
        app = await _app(discord, client)
        self.owner = self.ears.owner = app.owner
        if not app.servers:
            raise DiscordError("server", app.invite)
        running = asyncio.ensure_future(client.connect())
        ready = asyncio.ensure_future(client.wait_until_ready())
        await asyncio.wait({running, ready}, timeout=OPENS, return_when=asyncio.FIRST_COMPLETED)
        if not ready.done():
            ready.cancel()
            if running.done() and running.exception():
                raise running.exception()
            raise DiscordError("offline", "not ready in time")
        running.add_done_callback(lambda t: t.cancelled() or t.exception())
        channel = next((c for g in client.guilds for c in g.voice_channels if self.owner in c.voice_states), None)
        if channel is None:
            raise DiscordError("where")
        may = channel.permissions_for(channel.guild.me)
        if not (may.connect and may.speak):
            raise DiscordError("refused", "no permission")
        self._voice = await channel.connect(cls=self._kind_of_client(discord), timeout=OPENS, self_deaf=False)
        # Discord may report a connection before the call is ready for protected audio.
        # open() bounds the wait, including this negotiation, before the greeting.
        state = self._voice._connection
        while state.dave_protocol_version and not state.can_encrypt:
            await asyncio.sleep(0.02)
        state.add_socket_listener(self._packet)
        self.place = channel.name

    def _kind_of_client(self, discord):
        from discord.voice_state import VoiceConnectionState

        ears = self.ears

        class Hearing(discord.VoiceClient):
            def create_connection_state(self):
                return VoiceConnectionState(self, hook=ears.told)

            def send_audio_packet(self, data, *, encode=True):
                # A membership change can also interrupt protection during a sentence.
                if self._connection.dave_protocol_version and not self._connection.can_encrypt:
                    raise discord.ClientException("Voice encryption isn't ready")
                return super().send_audio_packet(data, encode=encode)
        return Hearing

    def _packet(self, data: bytes):
        voice = self._voice
        if voice is not None:
            self.ears.packet(data, voice._connection)

    def close(self):
        """Leave, and forget everything heard."""
        if self.closed or self._loop is None:
            self.closed = True
            return
        self.closed = True
        try:
            asyncio.run_coroutine_threadsafe(self._leave(), self._loop).result(12)
        except Exception as e:
            print(f"[discord] leaving didn't go smoothly ({e.__class__.__name__}).")
        self._loop.call_soon_threadsafe(self._loop.stop)

    async def _leave(self):
        try:
            if self._voice is not None:
                await asyncio.wait_for(self._voice.disconnect(force=True), 5)
        except Exception:
            pass  # closing the client ends it as well
        finally:
            if self._client is not None:
                await asyncio.wait_for(self._client.close(), 5)

    # ---------- who is there ----------
    def people(self) -> list[Person]:
        """Everyone in the channel he is in but himself and other bots."""
        voice = self._voice
        if voice is None or voice.channel is None:
            return []
        out = []
        for who, state in list(voice.channel.voice_states.items()):
            member = voice.guild.get_member(who)
            if who != self._client.user.id and not (member and member.bot):
                out.append(Person(who, who == self.owner, not (state.deaf or state.self_deaf)))
        return out

    def there(self) -> bool:
        """False once he has been put out, or the connection has been gone for a while."""
        if self.closed or self._voice is None:
            return False
        if self._voice.is_connected():
            self._gone_since = None
            return True
        self._gone_since = self._gone_since or time.monotonic()
        return time.monotonic() - self._gone_since < LOST and self._voice in self._client.voice_clients

    def heard(self) -> bool:
        """Whether he can be heard there: not once someone who runs the server has muted him."""
        me = self._voice.guild.me.voice if self._voice is not None and self._voice.guild.me else None
        return bool(me and not (me.mute or me.suppress))

    # ---------- his voice ----------
    def say(self, sounds, rate: int, stop=lambda: False) -> bool:
        """Play each piece of sound as it comes, and return once it has been heard. False if it wasn't all played."""
        import discord

        mouth = Mouth(rate)
        source = type("Voice", (discord.AudioSource,), {"read": lambda _: mouth.read(), "is_opus": lambda _: True})()
        over = threading.Event()
        failed = []

        def after(e):
            failed.append(e) if e else None
            over.set()
        begun = False
        try:
            for sound in sounds:
                if stop() or over.is_set() or not self.there() or not self.heard():
                    break
                mouth.add(sound)
                if not begun:
                    self._voice.play(source, after=after)
                    begun = True
            else:
                mouth.end()
        except (discord.ClientException, OSError):
            mouth.cut = True
            return False
        except BaseException:
            mouth.cut = True
            raise
        if not begun:
            return False
        if not mouth.ended:
            mouth.cut = True
        while not over.wait(0.05):
            if stop() or not self.there() or not self.heard():
                mouth.cut = True
                over.wait(1)
                break
        return mouth.ended and not mouth.cut and not failed
