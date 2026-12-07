# speakvora (Python)

```python
from speakvora import Speakvora
sv = Speakvora(os.environ["SPEAKVORA_KEY"])            # get a key at https://speakvora.com/dashboard
clip = sv.speak("Your order has shipped.", voice="ph_zoey")      # {"url": ..., "format": ...}
sv.prepare(["Your table is ready."])                    # make known lines instant
text = sv.listen(open("q.wav", "rb").read(), format="wav")["text"]
turn = sv.agent("ag_123", agent_key).turn(session="call-1", text="What time do you close?")
```

Errors are `SpeakvoraError` with `status`, `code` and a plain-language `fix`. Live streaming: `pip install "speakvora[stream]"`.
Full reference: https://speakvora.com/docs

## Fast streaming (0.7.0)

`speak()` returns a finished clip (`{"url": ...}`). `speak()` sends `stream=False`, so you get a finished clip in one call. The default voice is `ph_zoey` (English), one of the fastest. For the fastest first audio, on every plan, use `speak_stream()`. For Phonon (`ph_`) and Pocket (`pk_`) voices it makes one call straight to the speech server, and falls back to the two-call route if that server cannot take the request (measured speeds: https://speakvora.com/performance):

```python
s = sv.speak_stream("Your order is ready for pickup.", voice="ph_zoey")
if s.streaming:
    for pcm in s.chunks():      # raw 16-bit mono 24 kHz PCM bytes
        play(pcm)
else:
    download(s.url)             # the line was already stored: play this clip
```

`stream_direct()` takes the same one-call route and yields audio chunks directly.
