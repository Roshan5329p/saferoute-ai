"""Reproducible dataset ingestion script for SafeRoute AI ML pipeline.

Downloads the verified NHAI Indian Highways dataset (Zenodo DOI 10.5281/zenodo.16946653)
and UK DfT STATS19 2023/2024 collision & vehicle datasets, verifying integrity and writing
ml/data/raw/manifest.json with SHA-256 hashes, sizes, and raw line counts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import httpx

ML_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ML_ROOT / "data" / "raw"
MANIFEST_PATH = RAW_DIR / "manifest.json"
USER_AGENT = "SafeRouteAI-ML-Ingest/1.0"


@dataclass(frozen=True)
class DatasetSpec:
    key: str
    filename: str
    url: str
    license: str
    source: str
    domain: str


DATASETS: List[DatasetSpec] = [
    DatasetSpec(
        key="nhai_accidents",
        filename="nhai_accidents.csv",
        url="https://zenodo.org/api/records/16946653/files/ETP_4_New_Data_Accidents.csv/content",
        license="CC-BY-4.0",
        source="NHAI / Humera Khanum et al. (Zenodo 10.5281/zenodo.16946653)",
        domain="india_nhai_highways",
    ),
    DatasetSpec(
        key="stats19_collision_2023",
        filename="stats19_collision_2023.csv",
        url="https://data.dft.gov.uk/road-accidents-safety-data/dft-road-casualty-statistics-collision-2023.csv",
        license="OGL-v3.0",
        source="UK Department for Transport STATS19 (2023 Collisions)",
        domain="uk_dft_stats19_auxiliary",
    ),
    DatasetSpec(
        key="stats19_vehicle_2023",
        filename="stats19_vehicle_2023.csv",
        url="https://data.dft.gov.uk/road-accidents-safety-data/dft-road-casualty-statistics-vehicle-2023.csv",
        license="OGL-v3.0",
        source="UK Department for Transport STATS19 (2023 Vehicles)",
        domain="uk_dft_stats19_auxiliary",
    ),
    DatasetSpec(
        key="stats19_collision_2024",
        filename="stats19_collision_2024.csv",
        url="https://data.dft.gov.uk/road-accidents-safety-data/dft-road-casualty-statistics-collision-2024.csv",
        license="OGL-v3.0",
        source="UK Department for Transport STATS19 (2024 Collisions)",
        domain="uk_dft_stats19_auxiliary",
    ),
    DatasetSpec(
        key="stats19_vehicle_2024",
        filename="stats19_vehicle_2024.csv",
        url="https://data.dft.gov.uk/road-accidents-safety-data/dft-road-casualty-statistics-vehicle-2024.csv",
        license="OGL-v3.0",
        source="UK Department for Transport STATS19 (2024 Vehicles)",
        domain="uk_dft_stats19_auxiliary",
    ),
]


def _file_stats(path: Path) -> Dict[str, object]:
    sha256 = hashlib.sha256()
    line_count = 0
    size_bytes = 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            sha256.update(chunk)
            size_bytes += len(chunk)
            line_count += chunk.count(b"\n")
    return {
        "size_bytes": size_bytes,
        "sha256": sha256.hexdigest(),
        "raw_line_count": line_count,
    }


def download_datasets(force: bool = False) -> Dict[str, object]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    existing_manifest: Dict[str, object] = {}
    if MANIFEST_PATH.exists():
        try:
            existing_manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            existing_manifest = {}

    existing_files = existing_manifest.get("datasets", {}) if isinstance(existing_manifest, dict) else {}
    manifest_datasets: Dict[str, object] = {}

    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(headers=headers, follow_redirects=True, timeout=120.0) as client:
        for spec in DATASETS:
            target = RAW_DIR / spec.filename
            if target.exists() and target.stat().st_size > 0 and not force:
                print(f"[SKIP] {spec.filename} already exists ({target.stat().st_size:,} bytes)")
                stats = _file_stats(target)
                prev = existing_files.get(spec.key, {}) if isinstance(existing_files, dict) else {}
                downloaded_at = prev.get("downloaded_at_utc") or datetime.now(timezone.utc).isoformat()
            else:
                print(f"[DOWN] {spec.key} <- {spec.url}")
                tmp_path = target.with_suffix(".csv.part")
                with client.stream("GET", spec.url) as resp:
                    resp.raise_for_status()
                    with tmp_path.open("wb") as out:
                        for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                            if chunk:
                                out.write(chunk)
                tmp_path.replace(target)
                stats = _file_stats(target)
                downloaded_at = datetime.now(timezone.utc).isoformat()
                print(
                    f"[OK]   {spec.filename} | {stats['size_bytes']:,} bytes | "
                    f"lines={stats['raw_line_count']:,} | sha256={str(stats['sha256'])[:12]}..."
                )

            manifest_datasets[spec.key] = {
                "filename": spec.filename,
                "path": str(target.relative_to(ML_ROOT)).replace("\\", "/"),
                "url": spec.url,
                "license": spec.license,
                "source": spec.source,
                "domain": spec.domain,
                "downloaded_at_utc": downloaded_at,
                **stats,
            }

    manifest: Dict[str, object] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "datasets": manifest_datasets,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[DONE] Manifest written to {MANIFEST_PATH}")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest SafeRoute AI raw datasets")
    parser.add_argument("--force", action="store_true", help="Re-download existing files")
    args = parser.parse_args()
    download_datasets(force=args.force)


if __name__ == "__main__":
    main()
