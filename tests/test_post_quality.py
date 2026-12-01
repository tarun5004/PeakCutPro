"""Grounded post-text instructions and output hygiene; provider responses are stand-ins."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, ".")

with tempfile.TemporaryDirectory(prefix="pc-post-quality-") as data:
    os.environ.update(PEAKCUT_DATA=data, DATABASE_URL="")
    from studio import brain

    def check(name, ok):
        if not ok:
            raise AssertionError(name)
        print("PASS " + name)

    long_title = "A specific moment from the match with an unexpectedly difficult final challenge and a reaction"
    raw = {"title": long_title + " #viral", "description": "An actual moment in the match.",
           "hashtags": ["GTA6", "gta6", "viral", "FYP", "clutch", "trending"]}
    cleaned = brain._tidy(raw, 0, 9)
    check("generated titles fit the requested 70 character budget", len(cleaned["title"]) <= 70)
    check("title shortening does not leave half a word", long_title.startswith(cleaned["title"])
          and (len(cleaned["title"]) == len(long_title) or long_title[len(cleaned["title"])] == " "))
    check("generated titles do not contain hashtag padding", "#" not in cleaned["title"])
    check("generic discovery bait is dropped and tags do not repeat", cleaned["hashtags"] == ["GTA6", "clutch"])
    roman_title = brain._tidy({"title": "खेल में यह क्या हो गया " * 8}, 0, 9)["title"]
    check("Roman transliteration still respects the title budget", len(roman_title) <= 70)

    with patch.object(brain, "ask_ai", return_value=({"title": "A difficult shot", "description": "The player attempts a long shot.",
                                                   "hashtags": ["longshot"]}, "fixture", 0)) as ask:
        result = brain.post_text("I am going to try a shot from across the map", "A match")
        prompt = ask.call_args.args[0]
        check("metadata is grounded in the transcript rather than invented visuals", "Do not invent" in prompt
              and "transcript" in prompt and "visual" in prompt)
        check("prompt requests specific titles and forbids unsupported outcomes", "outcome" in prompt and "specific" in prompt)
        check("titles and subtitles remain different fields", set(result) == {"title", "description", "hashtags"})

print("ALL PASSED")
