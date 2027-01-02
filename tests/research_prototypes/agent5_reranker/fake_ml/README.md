Stand-ins for `torch` and `transformers`, for tests only. They hold no model: a score is counted from the numbers of the words. They lie in a folder of their
own that is on no path; `fake_runtime.py` copies them into a throw-away environment. `settings.json` beside the two packages says what is to go wrong.
