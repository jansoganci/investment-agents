"""The Daily Radar feed (docs/RADAR_CONTRACT.md): the last 90 days of the Eye's posts as `radar.v1` records, for a private
reader. The local database stays the source of truth and keeps everything.

    view       reads the database (never an article's text, never a holding) and builds the records
    contract   the radar.v1 shape; a batch that does not match it exactly is refused
    translate  the Turkish text of the Eye's English sentence, made once and stored
    changes    what a receiver does not have yet, in batches; `acknowledge` records what it took

    uv run python -m shared.radar status | build --out DIR | translate

No transport here: nothing is sent anywhere yet. Shared, because later agents read the same records."""
