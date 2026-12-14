import gzip
import hashlib
import json

from app.generator import load_fixture
from app.snapshots import (
    compute_input_hash,
    read_snapshot_meta,
    write_dataset_snapshot,
    write_dataset_snapshot_with_input_hash,
)


def test_snapshot_file_sha_and_embedded_input_hash(tmp_path):
    ds = load_fixture("small_main")
    path = tmp_path / "run.json.gz"

    file_sha, size, input_sha = write_dataset_snapshot_with_input_hash(ds, str(path))

    assert file_sha == hashlib.sha256(path.read_bytes()).hexdigest()
    assert size == path.stat().st_size
    assert input_sha == compute_input_hash(ds)

    with gzip.open(path, "rt", encoding="utf-8") as f:
        snapshot = json.load(f)
    assert snapshot["params"] == ds.params.to_dict()
    assert len(snapshot["candidates"]) == len(ds.candidates)
    assert len(snapshot["volunteers"]) == len(ds.volunteers)

    meta = read_snapshot_meta(str(path))
    assert meta["counts"]["volunteers"] == len(ds.volunteers)


def test_snapshot_helper_keeps_legacy_return_shape(tmp_path):
    ds = load_fixture("small_main")
    path = tmp_path / "legacy.json.gz"
    sha, size = write_dataset_snapshot(ds, str(path))
    assert sha == hashlib.sha256(path.read_bytes()).hexdigest()
    assert size == path.stat().st_size
