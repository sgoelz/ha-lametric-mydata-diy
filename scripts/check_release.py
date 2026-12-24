"""Verify release metadata in a checkout or extracted archive."""

import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
manifest = root / "custom_components/lametric_mydata_diy/manifest.json"
version = json.loads(manifest.read_text(encoding="utf-8"))["version"]
tag = f"v{version}"
if len(sys.argv) > 1 and sys.argv[1] != tag:
    sys.exit(f"Expected {tag} from manifest, got {sys.argv[1]}")
notes = root / "docs/release-notes" / f"{tag}.md"
if not notes.is_file() or notes.read_text(encoding="utf-8").splitlines()[:1] != [f"# {tag}"]:
    sys.exit(f"Missing or mismatched release notes for {tag}")
print(f"Verified {tag}")
