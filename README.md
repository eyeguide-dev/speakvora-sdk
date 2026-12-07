# Speakvora SDKs

Python and JavaScript clients for [Speakvora](https://speakvora.com): fast text to speech, speech to text, and offline voice packs.

```bash
pip install speakvora
```

```bash
npm install speakvora
```

Version 0.7.0. Python, or Node 18+ and any browser with `fetch`. Get a free key at https://speakvora.com/account.

**Free every month, no card:** 100,000 characters of speech (new text included) and 60 minutes of speech to text.

## Fastest speech

Audio arrives as it is generated. For Phonon (`ph_`) and Pocket (`pk_`) voices the request goes in one call straight to the speech server, with the two-call route as a fallback.

```python
import os
from speakvora import Speakvora

sv = Speakvora(os.environ["SPEAKVORA_KEY"])
for pcm in sv.stream_direct("Your order is ready.", voice="ph_zoey"):   # raw 16-bit mono 24 kHz PCM
    play(pcm)                                                           # your audio output
```

```js
const { Speakvora } = require("speakvora");

const sv = new Speakvora(process.env.SPEAKVORA_KEY);
for await (const pcm of sv.streamDirect("Your order is ready.", { voice: "ph_zoey" })) play(pcm);
```

Keep your key on a server. Do not ship it in a web page or an app.

## A finished audio file

```python
clip = sv.speak("Your order has shipped.", voice="ph_zoey")      # clip["url"], clip["format"]
sv.save("Your order has shipped.", "out.m4a", voice="ph_zoey")   # speak and download
```

```js
const clip = await sv.speak("Your order has shipped.", { voice: "ph_zoey" });   // clip.url
const { data } = await sv.audio("Your order has shipped.", { voice: "ph_zoey" });
```

## Speech to text

```python
print(sv.listen(open("question.wav", "rb").read(), format="wav")["text"])
```

```js
const { text } = await sv.listen(fs.readFileSync("question.wav"), { format: "wav" });
```

## Voices and languages

- Live voices in English, French, German, Spanish, Italian, Portuguese and Dutch. List them with `voices()`; `lang` must match the voice.
- Your own cloned voice (`cv_...`), made in the console.
- English accepts digits. In other languages, write numbers as words.
- Placeholders such as `(name)` are rejected: send the finished sentence.

## All methods

| What | Python | JavaScript |
|---|---|---|
| Stream audio | `stream_direct()`, `speak_stream()` | `streamDirect()`, `speakStream()` |
| Finished file | `speak()`, `save()` | `speak()`, `audio()`, `play()` (browser) |
| Prepare lines ahead (not billed) | `prepare()` | `prepare()` |
| Speech to text | `listen()` | `listen()` |
| Voices and phrases | `voices()`, `languages()`, `search()`, `library_stats()` | `voices()`, `languages()`, `search()`, `libraryStats()` |
| Offline packs | `packs()`, `pack_download()` | `packs()`, `packDownload()` |
| Check a webhook | `verify_webhook()` | `Speakvora.verifyWebhook()` |

Errors are `SpeakvoraError`, with `status`, `code` and a plain-language `fix`.

## Switching from another service

Existing code for Amazon Polly, OpenAI or ElevenLabs text to speech can point at Speakvora. See [Polly](https://speakvora.com/switch-from-amazon-polly), [OpenAI](https://speakvora.com/switch-from-openai-tts) and [ElevenLabs](https://speakvora.com/switch-from-elevenlabs).

## MCP server (Claude, Cursor and others)

```bash
claude mcp add --transport http speakvora https://speakvora.com/api/mcp --header "x-api-key: YOUR_KEY"
```

Tools: `speak`, `list_voices`, `search_phrases`. Registry name: `io.github.eyeguide-dev/speakvora` ([`server.json`](server.json)).

## Offline packs and industry agents

Paid once, and what you download keeps working.

- **Voice packs** ($14 to $199): recorded phrases with a manifest, `phrases.csv` and `LICENSE.txt`, to play offline in your own apps and devices. You may not resell the files or train speech models on them.
- **Industry agents** ($214 to $399 per business location): answer calls and texts and run on your own computer. The first 12 months of support and upgrades are included.

Browse them at https://speakvora.com/packs.

## Prices

Speech: $3 per million characters after the free allowance. Speech to text: $0.0015 per minute. No monthly fee and no minimum. Current prices: https://speakvora.com/pricing. Measured speeds and method: https://speakvora.com/performance.

## Good to know

- Voices are AI-generated. Tell people when they are hearing an automated voice where law or good practice requires it.
- Catalog-voice audio is stored at public, hard-to-guess links and may be reused for the same text. Do not send personal data through catalog voices.
- Safety-critical alerts must not depend on a network.
- Terms and privacy: https://speakvora.com/legal

## For AI assistants

[`docs/llms-full.txt`](docs/llms-full.txt) is a copy of https://speakvora.com/llms-full.txt.

## Contact and licence

support@speakvora.com. MIT licence, see [LICENSE](LICENSE). The Speakvora service itself is proprietary; this repository contains the client libraries and examples.
