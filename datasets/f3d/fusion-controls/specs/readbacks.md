<!-- SPDX-License-Identifier: CC0-1.0 -->
# Readback format

One JSON file per design, in `readbacks/`, with the id of the design as its name. This is `schema_version` 2. The script opens the exported `.f3d` as a new document and reads that document, so a readback describes the file.

## Top level

| Key | Content |
| --- | --- |
| `schema_version` | Version of this format |
| `id`, `file` | Id of the case and name of the design file |
| `license`, `app_version`, `built_utc`, `script_sha256` | Licence, Fusion version, time of the build, and the SHA-256 of each script and of the whole set |
| `units` | Units of the readback |
| `orientation` | The axis that points up, set by the script before the design exists |
| `case` | The case as it was built. It equals the line in `cases.jsonl`, except for the key `_names_done`, a mark that the build script leaves in mesh cases |
| `cloud` | How the design was exported |
| `steps` | Per step that made an object: step id, recipe, type and name of the object, and its index in the timeline before the export |
| `before_export`, `export_mismatch` | Totals of the design before the export, and each total that differs in the opened export |
| `readback` | What Fusion reported about the opened export, see below |
| `api_errors` | The path of each value in `readback` that the API refused, with its message |
| `api_required_defaults` | Values that the case left out, that the API requires, and that the build script chose |
| `expect`, `expect_mismatch` | Our estimate from before the build, and where Fusion's result differs from it |
| `file_blanked` | SHA-256 of the export as Fusion wrote it and of the published file, whose unused bytes in the material packages are zero; the number of material packages and of bytes that were not zero |
| `notes`, `status`, `export_ok`, `secs` | Remarks, result and duration of the build |

## Values

- A key that ends in `_mm`, `_mm2` or `_mm3` is in mm, mm2 or mm3, and one that ends in `_rad` in radians. The `value` of a parameter and every other number is in Fusion's internal units: cm, cm2, cm3 and radians. An `expression` is the text with its unit.
- A matrix has its rows in `rows_mm` or `transform_mm`, with the translation in mm in the last column.
- An API object is `{"type": ..., ...}`. A geometry has its defining values. A face or an edge has its body, its size, its place and its geometry. A feature, a component or a construction object has its name. A definition, a limit or a rule value has all its properties under `props`.
- A collection is `{"type", "count", "items"}`.
- A sketch entity is `{"type", "sketch", "id"}`. Its `id` is its kind and its place in that sketch, such as `curve:3` or `point:0`, and names the entry with this `id` in `sketches`.
- An enum is its integer in the API.
- A text that starts with `API_ERR` stands where the API refused to give a value. Such a value is unknown.
- A type without a rule in `suite_serialize.py` makes the case fail.

## `readback`

| Key | Content |
| --- | --- |
| `design_type` | `parametric` or `direct` |
| `timeline` | Marker position, count, groups with their members, and per item: index, name, type, `isSuppressed`, `isRolledBack`, `healthState`, message, group. The script opens every group first, so the members of a collapsed group stand here too. `collapsed` tells how the design has the group. Null for a direct design |
| `feature_props` | Per timeline item except sketches: its index, type, name and component. `props` has its properties with the marker before the item, where its inputs read. `at_end` has each property that gives another value at the end of the timeline, such as the faces that the feature makes |
| `sketches` | Every sketch: transform, axes, reference plane, points, curves, texts, constraints, dimensions and profiles |
| `bodies` | Per body: name, component, occurrence, solid or surface, volume, area, counts of faces, edges, vertices and shells, bounding box, visibility |
| `volume_mm3`, `area_mm2`, `bbox_mm` | Totals over all bodies in root space, each occurrence counted. Volume counts solids only |
| `body_count`, `mesh_body_count`, `mesh_triangles` | Number of solid and surface bodies, number of mesh bodies, and the triangles of each mesh body |
| `mesh` | Per mesh body: nodes, triangles, quads, polygons, face groups, area, volume, bounding box |
| `params` | User and model parameters: name, expression, value, unit, role, comment, feature |
| `occurrences`, `pending_snapshot` | Per occurrence: path, component, matrix, grounded flags, visibility. Whether a moved position waits to be captured |
| `joints` | Joints, as-built joints, joint origins, motion links, rigid groups and contact sets. The geometry of a joint has its axes `x`, `y` and `z`; `z` is the primary axis |
| `tspline` | The T-spline of each Form as text |
| `document_units` | Display unit of lengths |
| `canvases`, `decals`, `analyses` | Names of these objects |

These groups are present if the case lists them in its own `readback` key:

| Key | Content |
| --- | --- |
| `faces`, `edges` | Every face with its geometry, area, centroid and normal there; every edge with its geometry, length and end points |
| `sheet_metal` | The active sheet-metal rule: per value its number and its expression |
| `appearance`, `views`, `attributes` | Materials and appearances, named views, attributes |

`healthState`: 0 healthy, 1 warning, 2 error, 3 suppressed, 4 rolled back, 5 unknown.
