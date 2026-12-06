# Music credits

* Ice and Static, jheffer
* Red Grit, jheffer
* Linked Moves, jheffer

Re-encoded for the web with `scripts/encode_music.py` (48 kbps Opus and AAC).

Campaign pieces (`web/audio/campaign/`), re-encoded the same way:

* `map`: Slow Burn Between Voids, jheffer
* `inner`: Old Money, Tidy Laws, jheffer
* `ares`: Weary March, jheffer
* `belt`: Lived-In, jheffer
* `ring`: Cold Plant, jheffer
* `hulk`: not yet supplied, so the *Long Patience* plays the `map` piece

The campaign's ambience is generated in the browser by `web/js/ambience.js`, and its interface and travel cues are synthesised in `web/js/sfx.js`.

# Sound effects

Generated with the ElevenLabs sound-effects API by `scripts/generate_sfx.py` (see `web/audio/sfx/`).

# Voices

Spoken barks for the crew and guards, generated with the ElevenLabs text-to-speech API (premade voices Charlotte, Clyde, Callum, George, Daniel and Brian) by `scripts/generate_voices.py` (see `web/audio/voice/`).
