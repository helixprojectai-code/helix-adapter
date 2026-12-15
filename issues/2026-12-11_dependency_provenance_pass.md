# Dependency provenance pass — 2026-12-11

Run against every Python manifest in `~/helix/repos` (23 manifests, transitive closures resolved with
`pip install --dry-run --report`, publishers attributed from the PyPI JSON API). Script:
`~/ops/dep_provenance.py`; raw data `/tmp/dep_provenance.json`.

**Why:** the Reuters story on Platform One is not a malware story. Twenty-two Iron Bank container
images pulled code from Alibaba, Tencent, Huawei and Baidu — well-formed dependencies from vendors
whose release pipeline the Air Force cannot compel. A vulnerability scan flags none of it.

## Headline: the exposure the story describes is absent here

- **157 unique packages** across 23 manifests.
- **Zero jurisdiction-flagged publishers.** No package in any closure attributes to Alibaba, Tencent,
  Huawei, Baidu, ByteDance or Yandex. The estate does not have the Air Force's problem.

## What it does have

**Stale packages — no release in over 24 months (7):**

| package | last release | direct? |
|---|---|---|
| `colorama` | 2022-10-25 | **direct** |
| `mdurl` | 2022-08-14 | transitive |
| `distro` | 2023-12-24 | transitive |
| `shellingham` | 2023-10-24 | transitive |
| `sniffio` | 2024-02-25 | transitive |
| `itsdangerous` | 2024-04-16 | transitive |
| `isodate` | 2024-10-08 | transitive |

**Unattributed on PyPI (2 genuinely, 12 spuriously):** twelve of the thirteen flagged are `nvidia-*`
CUDA wheels, whose publisher is unmistakable from the name — a metadata gap in PyPI, not a provenance
gap. The two that are real:

- `azure-functions` (direct) — Microsoft, identifiable but unattributed;
- **`helix-ttd-gemini`** — this estate's own package, published to PyPI with **no author, no
  maintainer and no project URL**. The only attribution gap here that belongs to us.

Largest closures: `model-provenance-kit` 73 packages, `helix-ttd-gemini` 62, `HELIX-CORE/identity` 46.

## What the instrument does not measure — stated plainly

Staleness is a **proxy** for takeover risk, not the risk itself. The attack that worked in the wild
(xz-utils) needed an unmaintained project *plus* a maintainer handover, and the PyPI JSON API does not
expose per-release uploader identity or the maintainer set. What would: PyPI's release journal /
BigQuery dataset joined to the per-file uploader. Until that is wired, this pass answers "who publishes
it" and not "who published the version you have".

## Actions

1. **Fix the metadata on `helix-ttd-gemini`** — author, maintainer, project URLs. Five minutes, and it
   is the estate's own name on an unattributed artefact.
2. **Pin and hash the seven stale packages**, `colorama` first (it is direct). A locked hash means an
   update to a two-year-dormant package cannot land silently.
3. **Next instrument:** per-release uploader identity, so a handover is visible rather than inferred.
