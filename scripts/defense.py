"""为答辩准备独立的模拟库。首次生成，之后直接打开已有结果。"""

import argparse
import sys
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db
from app.generator import generate_preset
from app.stats import compute_stats


def prepare(directory: Path, preset: str, seed: int) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "demo.db"
    with closing(db.connect(path)) as conn:
        db.init_db(conn)
        runs = db.list_runs(conn, 1)
        if runs:
            print("打开已有演示库", path)
            return path
        if any(db.dataset_counts(conn).values()):
            print("保留现有数据，请在投档执行页新建运行。")
            return path
        start = time.perf_counter()
        dataset = generate_preset(preset, seed)
        params = replace(dataset.params, trace_level="full" if preset == "small" else "summary")
        counts = db.replace_dataset(conn, dataset, seed=None if preset == "small" else seed,
                                    delete_runs=False, note=f"答辩演示 {preset}")
        del dataset
        generated = time.perf_counter()
        print(counts, params, flush=True)
        run = db.create_run(conn, params, snapshot_dir=directory / "snapshots")
        created = time.perf_counter()
        db.execute_all(conn, run["id"])
        completed = time.perf_counter()
        summary = compute_stats(conn, run["id"])["summary"]
        measured = time.perf_counter()
        print(summary)
        print(f"生成入库 {generated-start:.2f}s，创建运行 {created-generated:.2f}s，"
              f"四批投档 {completed-created:.2f}s，统计 {measured-completed:.2f}s", flush=True)
        check = db.verify_run_db(conn, run["id"])
        if not check["ok"]:
            raise SystemExit(check["errors"])
        print("一致性校验通过")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preset", choices=["small", "medium", "demo", "full"], default="full")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--open", action="store_true", help="服务就绪后打开浏览器")
    args = parser.parse_args()
    directory = ROOT / "data" / "defense" / f"{args.preset}-{args.seed}"
    path = prepare(directory, args.preset, args.seed)
    if not args.prepare_only:
        import uvicorn
        from app.main import create_app

        app = create_app(path, directory / "snapshots")
        if args.open:
            import webbrowser

            class DemoServer(uvicorn.Server):
                async def startup(self, sockets=None):
                    await super().startup(sockets)
                    if self.started:
                        webbrowser.open(f"http://127.0.0.1:{args.port}/")

            DemoServer(uvicorn.Config(app, host="127.0.0.1", port=args.port)).run()
        else:
            uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
