<!-- SPDX-License-Identifier: CC0-1.0 -->
# Scripts that run inside Fusion

These scripts build designs from `cases.jsonl` and `bases.json` through Fusion's public Python API, read the values back and export the `.f3d` files.

| File | Task |
| --- | --- |
| `dm_suite.py` | Entry point: reads the job, builds each case in a new empty design, exports it, writes the readback |
| `suite_core.py` | Units, enum names, references by position, sketches |
| `suite_recipes.py` | One function per recipe of [vocabulary.md](../vocabulary.md#recipes) |
| `suite_readback.py` | The readback: opens every timeline group, steps the marker before each feature, reads all sketches |
| `suite_serialize.py` | Turns API objects into JSON; a type that it does not know makes the case fail |
| `dm_scrub.py` | Replaces local folders and account names in the readback |

## Version

Each readback holds the SHA-256 of these scripts under `script_sha256`, so it names the versions that made it.

## Use

1. Copy this folder to a place of your own and make a subfolder `queue` in it.
2. Write `queue/suite_job.json` with full paths: `{"cases": ".../cases.jsonl", "bases": ".../bases.json", "out": "...", "ids": ["pilot_extrude"]}`. Without `ids`, all cases are built.
3. Run `dm_suite.py` as a script in Fusion. It stops after 60 seconds (`time_limit_s` in the job changes that). If `queue/suite_result.json` has `"more": true`, run it again; finished cases are skipped.

Each case is built in a new empty design, exported and closed. The script then opens the export as a new local document, reads it back and closes it without saving.
