"""Build the standalone Carbon Holdernomics site (`holders.carbonphysics.ai`).

Copies `web/*` plus SHA-256-verified Carbon `Montreal` fonts, wordmark SVG, and
favicons from `carbon/dashboard` so nothing loads from external CDNs at runtime.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
from pathlib import Path

from carbon.dashboard.build import BRAND, BRAND_ASSETS, FAVICONS, REPOSITORY

WEB = Path(__file__).with_name("web")


def _verify_copy(src: Path, dst: Path, expected_sha256: str) -> None:
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    if digest != expected_sha256:
        raise ValueError(f"Digest mismatch for {src}: {digest} != {expected_sha256}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def build_holders_site(out_dir: str | Path, loyalty_json: str | Path | None = None) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    for source in sorted(WEB.rglob("*")):
        if source.is_file():
            target = out / source.relative_to(WEB)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)

    for repo_rel, (pub_rel, sha) in BRAND_ASSETS.items():
        _verify_copy(REPOSITORY / repo_rel, out / pub_rel, sha)

    for fav_name, sha in FAVICONS.items():
        _verify_copy(BRAND / fav_name, out / "brand" / fav_name, sha)

    if loyalty_json is not None:
        data_target = out / "data" / "loyalty.json"
        data_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(loyalty_json), data_target)

    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Build standalone Carbon Holdernomics site")
    parser.add_argument("--out", required=True, help="Output directory for built static assets")
    parser.add_argument("--loyalty-json", default=None, help="Optional live data/loyalty.json snapshot")
    args = parser.parse_args()
    build_holders_site(args.out, args.loyalty_json)


if __name__ == "__main__":
    main()
