# speakvora (JavaScript)

```js
const { Speakvora } = require("speakvora");
const sv = new Speakvora(process.env.SPEAKVORA_KEY);          // get a key at https://speakvora.com/dashboard
const clip = await sv.speak("Your order has shipped.", { voice: "ph_zoey" });   // { url, format, ... }
await sv.prepare(["Your table is ready."]);                    // make known lines instant
const { text } = await sv.listen(fs.readFileSync("q.wav"), { format: "wav" });   // speech to text
const turn = await sv.agent("ag_123", agentKey).turn({ session: "call-1", text: "What time do you close?" });
```

Errors are `SpeakvoraError` with `status`, `code` and a plain-language `fix`. Keep keys on a server; for browsers mint a 10-minute agent token with `agent(id).sessions()`.
Full reference: https://speakvora.com/docs

## Fast streaming (0.7.0)

`speak()` returns a finished clip (`{ url }`). `speak()` sends `stream: false`, so you get a finished clip in one call. The default voice is `ph_zoey` (English), one of the fastest. For the fastest first audio, on every plan, use `speakStream()`. For Phonon (`ph_`) and Pocket (`pk_`) voices it makes one call straight to the speech server, and falls back to the two-call route if that server cannot take the request (measured speeds: https://speakvora.com/performance):

```js
const s = await sv.speakStream("Your order is ready for pickup.", { voice: "ph_zoey" });
if (s.streaming) {
  for await (const pcm of s.chunks()) play(pcm);   // Uint8Array, raw 16-bit mono 24 kHz PCM
} else {
  download(s.url);                                 // the line was already stored: play this clip
}
```

`streamDirect()` takes the same one-call route and yields audio chunks directly.
