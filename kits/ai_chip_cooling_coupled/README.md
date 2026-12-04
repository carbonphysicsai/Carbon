# AI Chip Cooling coupled solve kit

Solve a coupled chip and cold-plate design yourself, with the same solver code as Carbon's reference method: a die transient,
then a steady die, then the cold plate, with the plate's cooling map handed back to the die. Use it to reproduce the public
method, make your own training rows and check a model against real solves. You do not need it to train or submit: the public
TRAIN rows ship with the exam.

Start with [MINER_GUIDE.md](MINER_GUIDE.md): inputs, public bounds, outputs, how the coupling works, commands and refusal codes.

Status: tested on one Carbon host (26 November 2026): `kit.py verify` OK, the local check passed, and one solve of the public
starter design S000 at `r1`, run by the guide's steps, reproduced Carbon's coupled reference solve of that design on all 3 die
passes, with Carbon's reference die image already present on that host. This is not a scientific, security or network qualification.

## What is in the kit

| Piece | File |
|---|---|
| Public bounds guard | `vendor/bounds/public_bounds.py` |
| Die deck (Elmer) with the plate cooling map | `vendor/stageA/f02_deck_stageA.py`, `vendor/hmap/hmap_deck.py` |
| Plate tool: the 50-channel cold-plate solve (OpenFOAM) | `vendor/plate/multichannel.py` |
| Coupled runner | `vendor/coupled/coupled_r.py`, with the files it imports in `vendor/c8b/` |
| Public die leakage law | `vendor/law/leak_bt31_signed.json` |
| 100 public starter designs | `starter_designs.json` |
| Commands: `verify`, `check`, `install-plate`, `solve`, `read` | `kit.py` |
| Self checks | `local_check.py`, `kit_selftest.py` |
| A small baseline to replace | `starter.py` |

`MANIFEST.json` pins every vendored file by sha256, and the repository files the kit runs. `kit.py verify` checks them all. Do
not edit or reformat the vendored files: the kit refuses other bytes.

Three files are kept byte-identical because the exam's public evidence file names them by digest:
`vendor/coupled/coupled_r.py`, `vendor/plate/multichannel.py` and `starter_designs.json`. Their comments and labels use
older internal wording, which is not an instruction to you, and `starter_designs.json` records an earlier digest of the
Stage A sums file. The kit revision that evidence file names is not a commit in this repository; the other files differ from
it in comments, text strings and the digests that pin them.

The kit's copies of `c8b_deck.py` and `c8b_r.py` carry no convergence scale value, so `c8b_r`'s own main path stops early. The
coupled runner does not use that path.

## The solver images

You need Linux and Docker.

- Plate solver, a public image pulled by digest:
  `docker pull opencfd/openfoam-default@sha256:33fb575aa9980d2bc42fd58c75ae698c489293ba30c991380fe3f899c622f319`
- Die solver (Elmer): build it from the sources lock in this repository, from the repository root:
  `bash scripts/dev/reference_packages/elmer/build.sh`

Carbon's reference die image has the id `sha256:fe8a5b1abebf56bbd9cd1aae2ee08f1825b2991abc0bb14b5be3fae26e6512ec`. It is a
locally built image and is not published. Your own build may get another id: pass it with `--elmer-image <your id>`, and the
results record both ids. A solve with your own build is not guaranteed to match Carbon's byte for byte.

## Levels

`--rung r1` (the default) solves the final plate pass at the level of the public TRAIN rows. `--rung r141` solves it on a finer
plate mesh, at much higher cost. `kit.py read` writes the level next to every output; do not mix levels when you train or compare.
