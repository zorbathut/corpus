<!-- SPDX-License-Identifier: CC0-1.0 -->
# Fusion controls

Synthetic Autodesk Fusion designs with known settings. Every design has a description of how it was built and a readback: what Fusion itself reported about the exported file. A decoder can be compared with the readback without a copy of Fusion.

This is the pilot group: 56 designs that together use nearly all recipes of [vocabulary.md](specs/vocabulary.md#recipes). Of these, 37 test the tools, and most of them combine several steps. The other 19 use one recipe each. The main set, in which each design differs from a base model in one setting, follows in the same layout.

Some of these designs may not decode in cadmpeg yet. They are included on purpose.

## Layout

| Path | Content |
| --- | --- |
| `files/pilot/<id>.f3d` | The design, exactly as Fusion exported it |
| `readbacks/pilot/<id>.json` | Fusion's readback of that design |
| `specs/pilot.md` | One section per design: base model, steps, result |
| `specs/vocabulary.md` | What the keys, references, base models and recipes mean |
| `specs/readbacks.md` | What the readback fields mean, and their units |
| `specs/cases.jsonl`, `specs/bases.json` | The same cases and base models as data |
| `specs/generate_cases.py` | Writes those two data files |
| `specs/fusion/` | The scripts that run inside Fusion: they build the designs from the data files and write the readbacks |
| `manifest.toml` | Checksum, notes and links for each design |

A design, its readback, its section in `specs/pilot.md` and its line in `specs/cases.jsonl` all have the same id.

## How the designs were made

- Fusion 2706.1.17, on 2026-12-21.
- A script built every design through Fusion's public Python API. Each one starts from a new empty design; no existing model was opened or imported.
- The script exported the design with `FusionArchiveExportOptions` and closed it. It then opened the exported file as a new document, read it back and closed it. No document was saved to the cloud.
- The script replaces local folders and account names in the readbacks by `<local>` and `<redacted>`. Nothing else in them is changed.

If the description and the readback disagree, the readback is right. `specs/pilot.md` names the cases where Fusion did something else than we asked for.

## The scripts

`generator` in the manifest names the entry point of the scripts that built every file of this set. Each readback holds their SHA-256. If a later group is built with changed scripts, [specs/fusion/README.md](specs/fusion/README.md) says what changed, and the files of the earlier groups stay as they are.

## Not included

- The recipes `boss` and `configuration`, which our Fusion account cannot use, and `merge_faces`, which Fusion refused in every case that we tried.
- The inputs of the Arrange in `pilot_constrain_arrange`: the API refused them.

## Licence

CC0-1.0, for the designs that we authored, their descriptions, the readbacks and the scripts. Fusion embeds data of its own material library in every `.f3d` export. The dedication does not cover that data.
