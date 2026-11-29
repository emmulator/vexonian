# Voices from a pack: options for Vexonian

2026-11-28. Prompted by The Empire Strikes Back 1.4 for the UVMC2, which stopped emulating its sound board
and plays recorded packs instead (`ESBSND.PCM`, `ESBVOICE.PCM`), with cleaned "HD" voices and the music
dipping under them. This note asks what of that suits Vexonian. Nothing here is built; it is for a decision.

## Where the voices stand today

Bosconian has 5 phrases in a 12 KB speech ROM (`bos1_9.5n`, `bos1_10.5m`, `bos1_11.5k`): 4-bit samples at
4,000 a second, about 6 seconds in all. The arcade's 52xx chip steps through them and the board filters the
result (high-pass 80 Hz, low-pass 2,400 Hz).

| sound mode | how a phrase is played | made when |
|---|---|---|
| JACK | `speech52.c` reads the ROM and runs the two filters, 528 samples per arcade frame | live, while the phrase plays |
| VECTREX (speaker) | `speech_smp.c` builds 16 kHz, 4-bit samples for the kit's sample player | once at start-up, in the PSRAM |

The JACK model was checked against MAME's 52xx-only recording: within 0.5 dB in third-octave bands, loudness
correlation 0.98. So the JACK voices are already close to the arcade's. The speaker voices are limited by the
Vectrex's own sound chip (4 bits), not by the source.

## What does not transfer from ESB

- **The music and most effects.** ESB's sound board takes commands ("play tune 7"), so a recording per
  command works. Bosconian's main CPU writes the tune chip's registers directly, every frame; there is no
  command to hang a recording on. The tunes stay emulated (`wsg.c`).
- **The 54xx noise effects** are command-driven and could in principle be recordings, but their own program
  now runs exactly (gate 33/34) and the player already supplies `namco54.zip`. A pack would save about 1.9 ms
  of a Vectrex frame at the price of a second file to make and a less exact sound. Not proposed.

## Options for the voices

### A. Render the phrases once at start-up, on the cartridge (no file for the player)

Run today's `speech52` model over each phrase at start-up and keep the 32 kHz result in the PSRAM
(6 s x 32,000 x 2 bytes = about 384 KB of the 8 MB). Playing a phrase is then a copy.

- Sound: identical to today, sample for sample (a gate can require exactly that).
- Saves: the two filters per sample while a phrase plays. **Not measured yet**: the spike recorder
  (`perfmon.py spikes`, column `s52_us`) will say what that is. If it is under ~0.3 ms a frame, A is not
  worth doing for speed alone.
- Because it runs once, it can afford a better reconstruction than the live model (see B) without costing
  play time.
- Risk: reading 16-bit samples out of the PSRAM during play (the field-text cache does this already).
- Size: small, about a day including the gate. Suits a dsh task with an exact-match gate.

### B. A voice pack made on the player's computer (`VEXVOICE.PCM` in `.roms/`)

A tool in `tools/` builds the pack from the player's own `bosco1.zip`; the cartridge plays it when present
and falls back to A (or today's model) when not. The pack is ROM-derived, so it is never distributed: each
player makes their own, as with the romset.

- Sound: could be cleaner than the arcade (noise removed, the 4-bit steps smoothed, fuller band). That is
  the point of ESB's "HD voices", and it is also the catch: **it stops being what the arcade sounded like**.
  A 4 kHz, 4-bit source has little to recover; how much better it can honestly get is unknown until tried.
- Cost to the player: one more step (run the tool, copy a file).
- Size: the tool is the work (a few days of listening and tuning, which needs the user's ears, not a gate).
- A sensible form: offer both, "VOICES ARCADE / CLEAN", arcade the default.

### C. The 52xx's own program (approved earlier, handoff F3)

Emulate the chip's program from `namco52.zip`, as was done for the 54xx.

- Sound: the last 0.5 dB and exact phrase timing. Probably inaudible next to today's model.
- Costs main-core time while a phrase plays, in the mode (JACK) that is short of it.
- Needs another file from the player.
- With A or B in place, C would only serve as a reference to check them against, on the desktop.

### D. Dip the music under the voices

ESB does it. The arcade does not, so by default it would be a departure. Cheap to add as an option
(a gain ramp in the jack mix) if wanted.

## Recommendation

1. Measure first: one console session with the spike recorder gives `s52_us` while a phrase plays.
2. If it matters (say over 0.3 ms a frame): do **A**. Same sound, no file, cheap, and it takes the 52xx
   out of the frame budget.
3. Shelve **C** as a console feature; keep the idea as a desktop reference only if a doubt about the
   model's timing ever comes up.
4. **B** and **D** only if the user wants voices clearer than the arcade's. They trade faithfulness for
   clarity, so they should be options, off by default.

## Open questions for the user

- Is "clearer than the arcade" wanted at all, or is the arcade's own sound the goal? (Decides B and D.)
- Should speaker mode's voices get more attention instead? They are the ones the user called soft and
  scratchy; their limit is the Vectrex sound chip, and neither A nor B changes that.
