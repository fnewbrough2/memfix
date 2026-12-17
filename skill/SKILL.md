---
name: memfix
description: Capture, split, and mark memory facts that exceed the length gate. Use when a fact is over the 450-character target, looks cut, or a capture must be marked rewritten for one bot.
---

# memfix capture workflow

Use this when a memory fact is over the gate or looks cut. Examples below use the synthetic slug `bot-alpha`. Status is per bot: the same fact text shared with `bot-beta` is a different capture.

1. **Capture** the full text, or the cut export, under the bot that owns it. This appends one record to `state/captures/<slug>.jsonl` and prints proposed parts. It does not save memory.

   ```bash
   memfix --capture - --bot bot-alpha --type world --meta world
   ```

   Paste the fact on stdin. A file path works in place of `-`.

2. **Forget** the old fact. Match the opening words shown in the capture or in `memfix --rewrite-pack bot-alpha`.

3. **Save** each proposed part as its own fact. Skip a cut tail. A cut tail needs source recovery before it can be saved:

   ```bash
   memfix --recover --root ./exports --transcript ./transcripts/bot-alpha.jsonl
   ```

   Do not invent a closing period and do not trim the tail into a fake complete sentence. `split_fact` is propose-only and keeps parts at or under 450 characters.

4. **Mark rewritten** with `--bot`. The slug must be the bot whose file holds the capture. This appends a status event only to `captures/<slug>.jsonl`:

   ```bash
   memfix --mark-rewritten <sha256> --bot bot-alpha
   ```

   The rewrite pack prints that command exactly. To close a capture without a rewrite:

   ```bash
   memfix --mark-resolved <sha256> --bot bot-alpha --reason "duplicate"
   ```

`--mark-rewritten` without `--bot` is an error. Marking `bot-beta` must not append to `bot-alpha.jsonl`, even when both captures share a sha256.

Check a tree before saving:

```bash
memfix ./exports/bot-alpha
```

Hard-fail at 500 characters or any cut marker. Warn on 451–499. The target is 450.
