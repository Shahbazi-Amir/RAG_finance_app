#!/usr/bin/env python3
"""Stage only the approved, pinned Worker payload into a fresh build context."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
from tempfile import TemporaryDirectory

ENGINE_SHA = "91a1a34628f221f7f8bc892a0fb6a917328817dae1328856d84aad7f880f406e"
C011_SHA = "a3ffce372eab24e210bedae9b2b6087dc2493e45805c4c27836d223a6578fe80"
C011_NAME = f"C011.population_boundary.{C011_SHA}.json"
PYTHON_VERSION = "3.11.18"
E5 = Path("models--intfloat--multilingual-e5-small/snapshots/614241f622f53c4eeff9890bdc4f31cfecc418b3")
SPARSE = Path("data/phase2/index/sparse_index_v1")
DENSE = Path("data/phase2/index/dense_index_v1/qdrant")
SPARSE_PINS = {
    "sparse_configuration_v1.json": "f0b6becdb096493ccfe491c04acec649216238f1e13a6124427994c23c9fd670",
    "sparse_documents_v1.jsonl": "104c1fb0aade4456bfd6ec7ce4466e3c09f95d916c079bf1a91f4767d1250d9f",
    "sparse_postings_v1.jsonl": "d2b1ceed5a62f9f0048ede8fa73ccde5299b4d85b4f3f164aefaa82d939257d0",
}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def relative_path(value):
    path = Path(value)
    if path.is_absolute() or not path.parts or any(
        part == ".." or part.startswith(".") for part in path.parts
    ):
        raise ValueError(f"unsafe asset path: {value}")
    return path


def file_inventory(root, *, ignore_manifest=False):
    inventory = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            raise ValueError(f"asset must be a regular file: {name}")
        if not (ignore_manifest and name == "manifest.json"):
            inventory[name] = sha256(path)
    return inventory


def copy_asset(root, relative, destination, expected=None):
    source = (root / relative_path(relative)).resolve(strict=True)
    if not source.is_relative_to(root) or not source.is_file():
        raise ValueError(f"asset is not a regular file within the input root: {relative}")
    if any(part.startswith(".") for part in source.relative_to(root).parts):
        raise ValueError(f"asset resolves into a hidden path: {relative}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    if expected is not None and sha256(destination) != expected:
        raise ValueError(f"pinned checksum mismatch: {relative}")


def copy_snapshot(repo, assets):
    source = repo / DENSE
    if source.resolve(strict=True) != source or not source.is_dir():
        raise ValueError("Qdrant snapshot must be an in-tree directory")
    copied = 0
    for path in sorted(source.rglob("*")):
        if path.name == ".lock":
            continue
        if path.is_symlink() and path.is_dir():
            raise ValueError("directory symlink in Qdrant snapshot")
        if path.is_dir():
            continue
        relative = path.relative_to(repo)
        copy_asset(repo, relative, assets / "repo" / relative)
        copied += 1
    if not copied:
        raise ValueError("Qdrant snapshot is empty")


def copy_models(hub, assets, contract):
    rank = contract["onnx"]
    rank_dir = relative_path(f"models--{rank['model_id'].replace('/', '--')}/snapshots/{rank['revision']}")
    for name in ("config.json", "modules.json", "1_Pooling/config.json", "tokenizer_config.json"):
        copy_asset(hub, E5 / name, assets / "hf/hub" / E5 / name)
    for names in (("model.safetensors", "pytorch_model.bin"),
                  ("tokenizer.json", "sentencepiece.bpe.model")):
        if not any((hub / E5 / name).is_file() for name in names):
            raise ValueError(f"missing E5 asset: {', '.join(names)}")
        for name in names:
            if (hub / E5 / name).is_file():
                copy_asset(hub, E5 / name, assets / "hf/hub" / E5 / name)
    for name in ("config_sentence_transformers.json", "sentence_bert_config.json",
                 "special_tokens_map.json", "added_tokens.json"):
        if (hub / E5 / name).is_file():
            copy_asset(hub, E5 / name, assets / "hf/hub" / E5 / name)
    model = relative_path(rank["model_alias_relative_inside_snapshot"])
    copy_asset(hub, rank_dir / model, assets / "hf/hub" / rank_dir / model, rank["model_sha256"])
    tokenizer = rank["tokenizer"]["files"]
    for name, pin in tokenizer.items():
        relative = rank_dir / relative_path(name)
        copy_asset(hub, relative, assets / "hf/hub" / relative, pin["sha256"])
    if "config.json" not in tokenizer and (hub / rank_dir / "config.json").is_file():
        copy_asset(hub, rank_dir / "config.json", assets / "hf/hub" / rank_dir / "config.json")


def prepare(args, output):
    assets = output / "assets"
    code = output / "code"
    code.mkdir()
    here = Path(__file__).resolve().parent
    for name in ("prepare.py", "preflight.py"):
        shutil.copyfile(here / name, code / name)
    for name in ("worker.py", "worker_startup_state.py"):
        shutil.copyfile(here.parent / name, code / name)
    copy_asset(args.engine.parent, args.engine.name, code / "engine.py", ENGINE_SHA)
    shutil.copyfile(here / "Dockerfile.portable", output / "Dockerfile.portable")

    copy_asset(args.artifacts, C011_NAME, assets / "artifacts" / C011_NAME, C011_SHA)
    contract = json.loads((assets / "artifacts" / C011_NAME).read_text())["execution_contract"]
    chunks = contract["input_pins"]["CHUNKS"]
    path = relative_path(chunks["path"])
    copy_asset(args.repo, path, assets / "repo" / path, chunks["file_bytes_sha256"])
    for name, expected in SPARSE_PINS.items():
        copy_asset(args.repo, SPARSE / name, assets / "repo" / SPARSE / name, expected)
    copy_snapshot(args.repo, assets)
    copy_models(args.hf / "hub", assets, contract)
    (assets / "manifest.json").write_text(json.dumps({
        "format": 1, "platform": "linux/amd64", "python": PYTHON_VERSION,
        "engine_sha256": ENGINE_SHA, "c011_sha256": C011_SHA,
        "runtime_versions": contract["runtime_versions"], "files": file_inventory(assets),
    }, indent=2, sort_keys=True) + "\n")

    runtime = output / "runtime"
    copy_asset(args.lock.parent, args.lock.name, runtime / "requirements.lock", args.lock_sha256)
    wheels = sorted(args.wheels.glob("*.whl"))
    if not wheels:
        raise ValueError("wheelhouse is empty")
    for wheel in wheels:
        copy_asset(args.wheels, wheel.name, runtime / "wheels" / wheel.name)
    (output / "build-inputs.json").write_text(json.dumps({
        "platform": "linux/amd64", "python": PYTHON_VERSION,
        "files": file_inventory(output),
    }, indent=2, sort_keys=True) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo", "artifacts", "hf", "engine", "lock", "wheels"):
        parser.add_argument(f"--{name}", type=lambda path: Path(path).resolve(strict=True), required=True)
    parser.add_argument("--lock-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-f0-9]{64}", args.lock_sha256):
        parser.error("--lock-sha256 must be the approved SHA-256")
    destination = args.output.resolve()
    if destination.exists() or any(
        destination.is_relative_to(getattr(args, name)) for name in ("repo", "artifacts", "hf", "wheels")
    ):
        parser.error("--output must be a new path outside the asset input trees")
    try:
        with TemporaryDirectory(prefix=".nb23-build-", dir=destination.parent) as scratch:
            output = Path(scratch) / "context"
            output.mkdir()
            prepare(args, output)
            output.rename(destination)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"prepare failed: {error}\n")
    print(destination / "build-inputs.json")


if __name__ == "__main__":
    main()
