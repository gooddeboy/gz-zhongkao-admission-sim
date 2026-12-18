"""数据快照与输入哈希。

每次投档运行都把输入数据写成不可变的 gzip JSON 快照，并计算：
- input_hash：只对输入数据（学校、考生、计划、资格、志愿）做规范化哈希，
  不包含 G₁/Δ/L 等运行参数，因此同一数据可以用不同规则参数重复运行；
- snapshot_sha256：快照文件本身的 SHA-256，用于校验文件完整性。
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from typing import Any

from .engine import Dataset


class SnapshotIntegrityError(ValueError):
    """运行快照缺失、损坏或哈希不一致。"""


class _HashWriter:
    """在写入底层文件的同时计算压缩后文件的 SHA-256。"""

    def __init__(self, raw) -> None:
        self.raw = raw
        self.sha = hashlib.sha256()
        self.size = 0

    def write(self, data: bytes) -> int:
        self.sha.update(data)
        self.size += len(data)
        return self.raw.write(data)

    def flush(self) -> None:
        self.raw.flush()


class _TextBuffer:
    """把大量细碎的字符串写入合并成较大的 UTF-8 块。

    快照序列化会逐行产生数十万次小写入；合并后可以显著减少
    gzip 与哈希对象的调用次数，不改变序列化文本内容。
    """

    def __init__(self, write_bytes, limit: int = 256 * 1024) -> None:
        self._write_bytes = write_bytes
        self._limit = limit
        self._parts: list[str] = []
        self._size = 0

    def write(self, text: str) -> None:
        if not text:
            return
        self._parts.append(text)
        self._size += len(text)
        if self._size >= self._limit:
            self.flush()

    def flush(self) -> None:
        if not self._parts:
            return
        self._write_bytes("".join(self._parts).encode("utf-8"))
        self._parts.clear()
        self._size = 0


def _write_sections(w, ds: Dataset) -> None:
    """写入不含 params 的数据区，字段顺序固定，保证哈希可复现。"""
    sections = [
        ("high_schools", [h.to_dict() for h in sorted(ds.high_schools.values(), key=lambda x: x.id)]),
        ("middle_schools", [m.to_dict() for m in sorted(ds.middle_schools.values(), key=lambda x: x.id)]),
        ("candidates", [c.to_dict() for c in sorted(ds.candidates.values(), key=lambda x: x.id)]),
        ("plans", [p.to_dict() for p in sorted(ds.plans.values(), key=lambda x: x.id)]),
    ]
    for idx, (name, rows) in enumerate(sections):
        if idx:
            w(",")
        w(f'"{name}":[')
        for i, row in enumerate(rows):
            if i:
                w(",")
            w(json.dumps(row, ensure_ascii=False, sort_keys=True))
        w("]")

    w(',"qualifications":[')
    quals = sorted(
        ds.qualifications,
        key=lambda q: (q.high_school_id, q.rank if q.rank is not None else 10**9, q.candidate_id),
    )
    for i, q in enumerate(quals):
        if i:
            w(",")
        w(json.dumps(q.to_dict(), ensure_ascii=False, sort_keys=True))
    w("]")

    w(',"volunteers":[')
    vols = sorted(ds.volunteers, key=lambda v: (v.candidate_id, v.batch, v.seq))
    for i, v in enumerate(vols):
        if i:
            w(",")
        w(
            '{"candidate_id":%d,"batch":%d,"seq":%d,"high_school_id":%d}'
            % (v.candidate_id, v.batch, v.seq, v.high_school_id)
        )
    w("]")


def write_dataset_snapshot_with_input_hash(
    ds: Dataset, path: str
) -> tuple[str, int, str]:
    """写完整快照（含运行参数），同时返回文件哈希与输入哈希。

    返回 ``(压缩文件 SHA-256, 压缩后字节数, 规范化输入 SHA-256)``。
    输入哈希与文件哈希在同一次序列化过程中计算，避免对大快照重复
    遍历和重复 JSON 序列化：前者基于规范化 UTF-8 文本，后者基于
    最终写入磁盘的 gzip 字节。
    """
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    input_hasher = hashlib.sha256()
    with open(path, "wb") as raw:
        # 直接对压缩后的文件字节做哈希，使 snapshot_sha256 真正对应下载文件。
        file_writer = _HashWriter(raw)
        with gzip.GzipFile(
            fileobj=file_writer, mode="wb", mtime=0, compresslevel=6
        ) as gz:
            file_text = _TextBuffer(gz.write)
            input_text = _TextBuffer(input_hasher.update)

            file_text.write('{"params":')
            file_text.write(
                json.dumps(ds.params.to_dict(), ensure_ascii=False, sort_keys=True)
            )
            file_text.write(",")
            input_text.write("{")

            def both(text: str) -> None:
                file_text.write(text)
                input_text.write(text)

            _write_sections(both, ds)
            input_text.write("}")
            file_text.write("}")
            file_text.flush()
            input_text.flush()
            gz.flush()
        file_writer.flush()
    return file_writer.sha.hexdigest(), os.path.getsize(path), input_hasher.hexdigest()


def write_dataset_snapshot(ds: Dataset, path: str) -> tuple[str, int]:
    """写完整快照（含运行参数），返回 (文件 sha256, 压缩后字节数)。"""
    sha, size, _ = write_dataset_snapshot_with_input_hash(ds, path)
    return sha, size


def compute_input_hash(ds: Dataset) -> str:
    """只对输入数据做规范化哈希，不受运行参数和 trace_level 影响。"""
    h = hashlib.sha256()

    def w(text: str) -> None:
        h.update(text.encode("utf-8"))

    w("{")
    _write_sections(w, ds)
    w("}")
    return h.hexdigest()


def read_snapshot_meta(path: str) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        data = json.load(f)
    return {
        "params": data.get("params", {}),
        "counts": {
            key: len(data.get(key, []))
            for key in (
                "high_schools", "middle_schools", "candidates",
                "plans", "qualifications", "volunteers",
            )
        },
    }


def read_dataset_snapshot(
    path: str, expected_sha256: str | None = None
) -> Dataset:
    """读取运行快照，并校验压缩文件的 SHA-256。"""
    try:
        with open(path, "rb") as f:
            payload = f.read()
    except OSError as exc:
        raise SnapshotIntegrityError(f"运行快照文件无法读取：{path}") from exc

    actual_sha256 = hashlib.sha256(payload).hexdigest()
    if expected_sha256 and actual_sha256 != expected_sha256:
        raise SnapshotIntegrityError(f"运行快照完整性校验失败：{path}")
    try:
        data = json.loads(gzip.decompress(payload).decode("utf-8"))
        return Dataset.from_dict(data)
    except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        raise SnapshotIntegrityError(f"运行快照内容损坏：{path}") from exc
