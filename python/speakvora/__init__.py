"""Speakvora Python SDK 0.5.0: text to speech, speech to text, phrase library, offline packs, voice agents and live streaming.
Standard library only (live streaming needs the optional `websockets` package). Keep your API key on a server.

    from speakvora import Speakvora
    sv = Speakvora(os.environ["SPEAKVORA_KEY"])
    clip = sv.speak("Your order has shipped.", voice="ph_zoey")       # {"url": ..., "format": ..., "lane": ...}
    sv.prepare(["Your table is ready.", "Your order is on the way."])  # make known lines instant
    text = sv.listen(open("q.wav", "rb").read(), format="wav")["text"]  # speech to text
    reply = sv.agent("ag_123", agent_key).turn(session="call-1", text="What time do you close?")
"""
import base64, hashlib, hmac, json, re, time, urllib.error, urllib.parse, urllib.request

__version__ = "0.7.0"
FAST_URL = "https://speakvora-server-1.tail00f11b.ts.net:10000/v1/stream"      # one call, no ticket: Phonon (ph_) and Pocket (pk_) voices
DEFAULT_BASE = "https://speakvora.com/api"


class SpeakvoraError(Exception):
    def __init__(self, status, body):
        body = body if isinstance(body, dict) else {}
        super().__init__(body.get("message") or body.get("error") or f"http_{status}")
        self.status, self.code, self.fix, self.body = status, body.get("error"), body.get("fix"), body


def _b64(data):
    return data if isinstance(data, str) else base64.b64encode(bytes(data)).decode()


class Agent:
    def __init__(self, sv, agent_id, key):
        self._sv, self._p, self._k = sv, f"/v1/agents/{urllib.parse.quote(agent_id, safe='')}", key

    def turn(self, session=None, text=None, audio=None, start=False, interrupted=None):
        body = {"session": session, **({"text": text} if text else {}), **({"audio_b64": _b64(audio)} if audio else {}), **({"start": True} if start else {}), **({"interrupted": interrupted} if interrupted else {})}
        return self._sv._req(self._p + "/turn", body, key=self._k)

    def call(self, to):
        """The agent phones this number (testing; five a day)."""
        return self._sv._req(self._p + "/call", {"to": to}, key=self._k)

    def inbound(self):
        """Web addresses to put on your own Twilio number so people can call and text the agent: {"voice_url", "sms_url", "how"}."""
        return self._sv._req(self._p + "/inbound", {}, key=self._k)

    def sessions(self):
        return self._sv._req(self._p + "/sessions", {}, key=self._k)             # mints a 10-minute browser token

    def interrupt(self, session, generation, played):
        return self._sv._req(self._p + "/interrupt", {"session": session, "generation": generation, "played": played}, key=self._k)


class Speakvora:
    def __init__(self, key, base=DEFAULT_BASE, timeout=60):
        if not key:
            raise ValueError("Speakvora: API key required")
        self.key, self.base, self.timeout = key, base.rstrip("/"), timeout
        self.direct, self._direct_off_until = True, 0.0           # direct=False always uses the ticket (session) route

    def _req(self, path, data=None, key=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(data).encode() if data is not None else None, method="POST" if data is not None else "GET",
                                     headers={"content-type": "application/json", "x-api-key": key or self.key, "user-agent": f"speakvora-python/{__version__}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read() or b"{}")
            except ValueError:
                body = {}
            raise SpeakvoraError(e.code, body)

    # speech
    def speak(self, text, voice="ph_zoey", lang="en", fast=False, marks=False, stream=False, style=None):   # style is accepted so older code keeps working; it is ignored
        """A finished clip: {"url": ...}. This method sends stream=False so you always get a url (use speak_stream for the fast 44 ms stream, or stream=True here for the raw stream session).
        marks=True also returns speech marks (exact sentence times; word times measured from the audio, see precision.words: model_aligned, aligned or estimated) for live-generated text. voice: a catalog id (ph_zoey...) or your own voice (cv_...)."""
        return self._req("/v1/speak", {"text": text, "voice": voice, "lang": lang, "stream": bool(stream), **({"fast": True} if fast else {}), **({"marks": True} if marks else {})})

    def speak_stream(self, text, voice="ph_zoey", lang="en", chunk=4800):
        """Fast streaming on every plan. Phonon and Pocket voices (ph_, pk_) go in one call to the streaming server; if it cannot take the request, and for other voices, the two-call route is used. Returns a SpeechStream:
            s = sv.speak_stream("Your order is ready.")
            if s.streaming:
                for pcm in s.chunks():      # raw 16-bit mono 24 kHz PCM, play each chunk as it arrives
                    play(pcm)
            else:
                download(s.url)             # the line was already stored: play this clip instead
        """
        resp = self._open_fast(text, voice, lang)
        if resp is not None:
            return SpeechStream(self, {}, text, voice, lang, chunk, response=resp)
        j = self._req("/v1/speak", {"text": text, "voice": voice, "lang": lang, "stream": True})
        return SpeechStream(self, j, text, voice, lang, chunk)

    def _open_fast(self, text, voice, lang):
        """The open audio response from the one-call route, or None to use the two-call route. Only against the public API (a custom base keeps its own routes)."""
        key, url = getattr(self, "key", None), FAST_URL
        if not url or not key or not voice.startswith(("ph_", "pk_")) or "speakvora.com" not in self.base:
            return None
        import uuid
        req = urllib.request.Request(url, data=json.dumps({"text": text, "voice": voice, "lang": lang, "format": "pcm", "request_id": uuid.uuid4().hex}).encode(), method="POST",
                                     headers={"content-type": "application/json", "authorization": "Bearer " + key, "user-agent": f"speakvora-python/{__version__}"})
        try:
            return urllib.request.urlopen(req, timeout=min(self.timeout, 5))
        except Exception:  # noqa: BLE001 - busy, down or refused: the two-call route answers, with its own clear error
            return None

    # ---- direct streaming: audio starts after the first sentence, straight from the speech server
    def session(self, refresh_before=60):
        """A streaming session (token, stream_url, expiry, character budget). Cached and renewed automatically; POST /v1/session."""
        s = getattr(self, "_session", None)
        if not s or s["expires_at"] - time.time() < refresh_before:
            s = self._session = self._req("/v1/session", {})
        return s

    def stream_direct(self, text, voice="ph_zoey", lang="en", format="pcm", request_id=None, retries=2):
        """Yields audio as it is generated. format "pcm": raw 16-bit mono 24 kHz bytes per sentence. format "events": dicts {"i","text","pcm_b64"} per sentence and a final {"done": True}.
        The same request_id is reused when a connection fails and the request is retried, so you are never billed twice for one request. Close the generator to stop (barge-in): the lane stops generating."""
        import uuid
        rid = request_id or uuid.uuid4().hex; last = None
        for attempt in range(retries + 2):                       # one extra pass: a refused one-call attempt never uses up a retry
            use_direct = self.direct and "speakvora.com" in self.base and str(voice).startswith(("ph_", "pk_")) and time.time() >= self._direct_off_until
            if use_direct:                                             # fastest: the first audio arrives on the first request
                url, bearer = FAST_URL, self.key
            else:
                sess = self.session(); url, bearer = sess["stream_url"], sess["token"]
            req = urllib.request.Request(url, data=json.dumps({"text": text, "voice": voice, "lang": lang, "format": format, "request_id": rid}).encode(), method="POST",
                                         headers={"content-type": "application/json", "authorization": "Bearer " + bearer, "user-agent": f"speakvora-python/{__version__}"})
            got = 0
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    if format == "events":
                        for line in r:
                            if line.strip():
                                ev = json.loads(line); got += 1; yield ev
                    else:
                        while True:
                            b = r.read(4800)
                            if not b:
                                return
                            got += 1; yield b
                    return
            except urllib.error.HTTPError as e:
                if use_direct and e.code in (400, 401, 402, 429, 503):   # one-call route paused or refused: the ticket route gives the exact answer
                    self._direct_off_until = time.time() + 60; last = e; continue
                if e.code in (401, 410):
                    self._session = None; last = e; continue              # token expired: get a new one and retry the same request id
                if e.code in (429, 503) and attempt < retries:
                    time.sleep(float(e.headers.get("Retry-After", "1"))); last = e; continue
                try:
                    body = json.loads(e.read() or b"{}")
                except ValueError:
                    body = {"error": getattr(e, "reason", "")}
                raise SpeakvoraError(e.code, body if isinstance(body, dict) and "error" in body else {"error": str(body.get("detail", e.code)) if isinstance(body, dict) else str(e.code)})
            except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
                if got:                                                    # audio already started: do not replay it; the caller decides
                    raise
                if use_direct:
                    self._direct_off_until = time.time() + 60
                last = e
        raise SpeakvoraError(503, {"error": "stream_unavailable", "message": str(last)})

    def speak_audio(self, text, voice="ph_zoey", lang="en", **kw):
        """One request, the audio bytes in the response (no second download). Returns (bytes, content_type, info)."""
        req = urllib.request.Request(self.base + "/v1/speak", data=json.dumps({"text": text, "voice": voice, "lang": lang, "return": "audio", **kw}).encode(), method="POST",
                                     headers={"content-type": "application/json", "x-api-key": self.key, "user-agent": f"speakvora-python/{__version__}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data, ct = r.read(), r.headers.get("content-type", "")
                if ct.startswith("audio/"):
                    return data, ct, {"url": r.headers.get("x-sv-url"), "source": r.headers.get("x-sv-source")}
                j = json.loads(data or b"{}")                              # large clip or unreadable file: the normal answer, fetch the link
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read() or b"{}")
            except ValueError:
                body = {}
            raise SpeakvoraError(e.code, body)
        with urllib.request.urlopen(j["url"], timeout=self.timeout) as r:
            return r.read(), r.headers.get("content-type", ""), {"url": j["url"], "source": "live" if j.get("live") else "library"}

    def prepare(self, texts, voice="ph_zoey", lang="en"):
        """Get up to 200 lines ready ahead of time so speak() returns them quickly. Not billed."""
        return self._req("/v1/prepare", {"texts": list(texts), "voice": voice, "lang": lang})

    def save(self, text, path, **kw):
        clip = self.speak(text, **kw)
        with urllib.request.urlopen(clip["url"], timeout=self.timeout) as r, open(path, "wb") as f:
            f.write(r.read())
        return clip

    # speech to text
    def listen(self, audio, format="wav", language=None):
        """audio: bytes or a base64 string; 1 KB to 4.5 MB per call."""
        return self._req("/v1/listen", {"audio_base64": _b64(audio), "format": format, **({"language": language} if language else {})})

    # library
    def voices(self): return self._req("/v1/voices")
    def polly(self):
        """boto3-Polly-shaped adapter: synthesize_speech and describe_voices."""
        return PollyCompat(self)
    def languages(self): return self._req("/v1/languages")
    def search(self, q, lang="en", limit=10): return self._req(f"/v1/search?q={urllib.parse.quote(q)}&lang={lang}&limit={limit}")
    def library_stats(self): return self._req("/library/stats")

    # offline packs
    def packs(self): return self._req("/v1/packs")
    def pack_download(self, pack_id):
        """After the pack is bought on your account: {"url": ...} to a zip, valid 5 minutes. Raises SpeakvoraError(402, code pack_not_purchased) otherwise."""
        return self._req(f"/v1/packs/{urllib.parse.quote(pack_id, safe='')}/download")

    # agents
    def agent(self, agent_id, agent_key=None):
        return Agent(self, agent_id, agent_key or self.key)

    # live streaming (optional dependency: pip install websockets)
    async def stream_speak(self, ws_url, text, voice="ph_zoey", lang="en"):
        """Async generator: yields {"type":"audio","url":...} for each sentence as it is ready, then stops at "done"."""
        import websockets
        async with websockets.connect(ws_url) as ws:
            await ws.send(json.dumps({"type": "auth", "key": self.key})); first = json.loads(await ws.recv())
            if first.get("type") != "ready":
                raise SpeakvoraError(401, first)
            await ws.send(json.dumps({"type": "speak", "id": "1", "text": text, "voice": voice, "lang": lang}))
            while True:
                m = json.loads(await ws.recv())
                if m["type"] == "error":
                    raise SpeakvoraError(400, m)
                yield m
                if m["type"] == "done":
                    return


# Amazon Polly voice names mapped to the closest Speakvora catalog voice (same gender and accent). Native ids (ph_zoey, ph_delia, cv_...) pass through unchanged.
POLLY_VOICES = {"Joanna": "ph_delia", "Ivy": "ph_zoey", "Kendra": "ph_everly", "Kimberly": "ph_harper", "Salli": "ph_juniper", "Ruth": "ph_hadley", "Danielle": "ph_morwenna", "Joey": "ph_micah", "Justin": "ph_toby", "Kevin": "ph_teddy",
                "Matthew": "ph_easton", "Stephen": "ph_russell", "Gregory": "ph_preston", "Amy": "ph_pippa", "Emma": "ph_maeve", "Brian": "ph_alfie", "Arthur": "ph_edwin"}    # closest same-gender Phonon voice (fast, and speech marks are model-aligned on these); listen and choose, or pass a Speakvora voice id
POLLY_LANGS = {"en-US": "en", "en-GB": "en", "en-AU": "en", "en-IN": "en", "es-ES": "es", "es-MX": "es", "es-US": "es", "fr-FR": "fr", "fr-CA": "fr", "it-IT": "it", "pt-BR": "pt", "pt-PT": "pt", "hi-IN": "hi", "ja-JP": "ja", "cmn-CN": "zh"}


def polly_marks(marks, text, types=("word", "sentence")):
    """Speakvora speech marks -> Amazon Polly speech mark objects, sorted by time: {"time", "type", "start", "end", "value"}. start and end are UTF-8 byte offsets into `text` (end exclusive), found by matching each word in order;
    a word we spoke differently (a number read out) keeps the offset of the last matched word. The time of a sentence mark is the start of its first word, as in Polly."""
    out, cur = [], 0
    def b(i): return len(text[:i].encode("utf-8"))
    for sent in marks.get("sentences", []):
        words = sent.get("words", [])
        s_start, s_end = None, None
        rows = []
        for w in words:
            v = re.sub(r"^[^\w$%@#&]+|[^\w$%@#&]+$", "", w["word"]) or w["word"]
            i = text.find(v, cur)
            if i < 0: i = text.lower().find(v.lower(), cur)
            if i >= 0:
                a, e = i, i + len(v); cur = e
            else:
                a = e = cur
            rows.append({"time": int(w["start_ms"]), "type": "word", "start": b(a), "end": b(e), "value": v})
            if s_start is None: s_start = a
            s_end = e
        if "sentence" in types and rows:
            out.append({"time": rows[0]["time"], "type": "sentence", "start": b(s_start), "end": b(s_end), "value": sent.get("text", "")})
        if "word" in types:
            out += rows
    return sorted(out, key=lambda m: (m["time"], 0 if m["type"] == "sentence" else 1))


class PollyCompat:
    """Drop-in for the two boto3 Polly calls most apps use. Replace
        polly = boto3.client("polly")
    with
        polly = Speakvora("sv_live_...").polly()
    and keep polly.synthesize_speech(Text=..., VoiceId="Joanna", OutputFormat="mp3") and polly.describe_voices() as they are.
    Speech marks work the Amazon way: synthesize_speech(Text=..., VoiceId=..., OutputFormat="json", SpeechMarkTypes=["word", "sentence"]) returns newline-delimited JSON, one object per mark, {"time": ms, "type": "word", "start": byte offset, "end": byte offset, "value": "Hello"}.
    Offsets are UTF-8 byte offsets into the Text you sent; where we spoke different words (numbers and dates are read out), the offset points at the nearest matched word. "viseme" and "ssml" mark types are not supported.
    Not supported (raises ValueError, never silently ignored): TextType="ssml", OutputFormat other than "mp3" (and "json" for speech marks), viseme/ssml marks, lexicons."""

    def __init__(self, sv): self.sv = sv

    def synthesize_speech(self, Text, VoiceId="Joanna", OutputFormat="mp3", Engine=None, LanguageCode=None, TextType="text", SampleRate=None, SpeechMarkTypes=None, LexiconNames=None, **_):
        import io
        if TextType != "text": raise ValueError("Speakvora does not read SSML; send plain text (TextType='text')")
        if LexiconNames: raise ValueError("lexicons are not supported through the Polly adapter")
        voice = POLLY_VOICES.get(VoiceId, VoiceId)
        lang = POLLY_LANGS.get(LanguageCode, (LanguageCode or "en").split("-")[0]) if LanguageCode else "en"
        if SpeechMarkTypes:
            if OutputFormat != "json": raise ValueError("speech marks need OutputFormat='json', as in Amazon Polly")
            bad = [t for t in SpeechMarkTypes if t not in ("word", "sentence")]
            if bad: raise ValueError("Speakvora supports word and sentence speech marks, not %s" % ", ".join(map(str, bad)))
            r = self.sv.speak(Text, voice=voice, lang=lang, marks=True)
            if not r.get("marks"): raise ValueError(r.get("marks_note") or "speech marks are not available for this text")
            body = "".join(json.dumps(m, separators=(",", ":"), ensure_ascii=False) + "\n" for m in polly_marks(r["marks"], Text, SpeechMarkTypes)).encode("utf-8")
            return {"AudioStream": io.BytesIO(body), "ContentType": "application/x-json-stream", "RequestCharacters": len(Text), "ResponseMetadata": {"HTTPStatusCode": 200}}
        if OutputFormat != "mp3": raise ValueError("Speakvora returns mp3; for raw audio use stream_direct(format='pcm')")
        data, ctype, info = self.sv.speak_audio(Text, voice=voice, lang=lang)
        return {"AudioStream": io.BytesIO(data), "ContentType": ctype or "audio/mpeg", "RequestCharacters": len(Text), "ResponseMetadata": {"HTTPStatusCode": 200}}

    def describe_voices(self, Engine=None, LanguageCode=None, IncludeAdditionalLanguageCodes=False, **_):
        inv = {v: k for k, v in POLLY_VOICES.items()}
        out = []
        for v in self.sv.voices().get("voices", []):
            vid = v.get("id") or v.get("voice")
            if not vid: continue
            out.append({"Id": inv.get(vid, vid), "Name": inv.get(vid, v.get("name", vid)), "Gender": v.get("gender", ""), "LanguageCode": v.get("lang", "en"), "SpeakvoraId": vid})
        return {"Voices": out}


def verify_webhook(secret, raw_body, headers, tolerance=300):
    h = {k.lower(): v for k, v in headers.items()}
    ts, sig = h.get("x-speakvora-timestamp"), h.get("x-speakvora-signature")
    if not ts or not sig or abs(time.time() - int(ts)) > tolerance:
        return False
    body = raw_body if isinstance(raw_body, bytes) else raw_body.encode()
    return hmac.compare_digest(hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest(), sig)


class SpeechStream:
    """The answer to speak_stream: streaming is True when audio can be read from chunks(), False when the line was already stored (then url is the clip)."""

    def __init__(self, client, j, text, voice, lang, chunk, response=None):
        self._c, self._j, self._text, self._voice, self._lang, self._chunk, self._resp = client, j, text, voice, lang, chunk, response
        self.streaming = response is not None or bool(j.get("stream_url") and j.get("token"))
        self.url = j.get("url")
        self.audio_format = j.get("audio_format", "audio/L16;rate=24000;channels=1")
        self.info = j

    def chunks(self):
        """Yields raw 16-bit mono 24 kHz PCM bytes as they arrive. Empty when streaming is False."""
        if not self.streaming:
            return
        if self._resp is not None:
            with self._resp as r:
                while True:
                    b = r.read(self._chunk)
                    if not b:
                        return
                    yield b
        j = self._j
        req = urllib.request.Request(j["stream_url"], data=json.dumps((j.get("request") or {}).get("body") or {"text": self._text, "voice": self._voice, "lang": self._lang}).encode(), method="POST",
                                     headers={"content-type": "application/json", "authorization": "Bearer " + j["token"], "user-agent": f"speakvora-python/{__version__}"})
        try:
            with urllib.request.urlopen(req, timeout=self._c.timeout) as r:
                while True:
                    b = r.read(self._chunk)
                    if not b:
                        return
                    yield b
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read() or b"{}")
            except ValueError:
                body = {}
            raise SpeakvoraError(e.code, body if isinstance(body, dict) and "error" in body else {"error": "stream_failed", "message": str(e.code)})
