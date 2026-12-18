"""Bundle resolution, SHA-256 verification, safe ZIP unpacking, and model cache discovery."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import tempfile
import sys
from types import ModuleType
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
CONFIG = json.loads((HERE / "data_config.json").read_bytes().decode("utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def discover_main_repo_root() -> Path | None:
    """Resolve the main repository root when running from a git worktree."""
    dot_git = REPO_ROOT / ".git"
    if dot_git.is_file():
        text = dot_git.read_text(encoding="utf-8", errors="ignore").strip()
        if text.startswith("gitdir:"):
            gitdir = Path(text.split(":", 1)[1].strip())
            if not gitdir.is_absolute():
                gitdir = (REPO_ROOT / gitdir).resolve()
            # <main_repo>/.git/worktrees/<name> -> parent.parent.parent is <main_repo>
            for ancestor in (gitdir.parent.parent.parent, gitdir.parent.parent):
                if (ancestor / ".git").exists() and ancestor != REPO_ROOT:
                    return ancestor
    return None


def state_dir() -> Path:
    default = REPO_ROOT / ".runtime/v10"
    p = Path(os.environ.get("VTLS_STATE_DIR", str(default))).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_zip_members(archive: zipfile.ZipFile):
    for info in archive.infolist():
        if info.is_dir():
            continue
        name = info.filename
        if name.startswith(("/", "\\")) or ":" in name or "\\" in name:
            raise ValueError(f"Unsafe ZIP entry path: {name}")
        parts = Path(name).parts
        if not parts or any(part in {"", ".", ".."} for part in parts):
            raise ValueError(f"Traversal ZIP entry path: {name}")
        if info.create_system == 3 and stat.S_ISLNK(info.external_attr >> 16):
            raise ValueError(f"Symlink ZIP entry rejected: {name}")
        yield info


def extract_bundle_zip(zip_path: Path) -> Path:
    zip_path = zip_path.resolve()
    if not zip_path.is_file():
        raise FileNotFoundError(f"Bundle ZIP not found: {zip_path}")
    digest16 = sha256_file(zip_path)[:16]
    dest = state_dir() / "extracted-bundles" / digest16
    if (dest / "dataset/candidate_manifest.json").is_file() and (dest / "bm25/index_manifest.json").is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="v10-extract-", dir=str(dest.parent)))
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in safe_zip_members(zf):
                target = (tmp_dir / info.filename).resolve()
                if not target.is_relative_to(tmp_dir.resolve()):
                    raise ValueError(f"ZIP path escape: {info.filename}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        # Support either flat layout (dataset/, bm25/) or single nested root dir
        if not (tmp_dir / "dataset/candidate_manifest.json").is_file():
            children = [c for c in tmp_dir.iterdir() if c.is_dir()]
            if len(children) == 1 and (children[0] / "dataset/candidate_manifest.json").is_file():
                inner = children[0]
                for item in list(inner.iterdir()):
                    shutil.move(str(item), str(tmp_dir / item.name))
                inner.rmdir()
        if dest.exists():
            shutil.rmtree(dest)
        tmp_dir.replace(dest)
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    return dest


def resolve_bundle_dir(explicit: Path | str | None = None) -> Path:
    """Resolve v10-003 bundle directory or ZIP without hardcoding machine-specific drive letters."""
    supplied = explicit if explicit is not None else (
        os.environ.get("VTLS_V10_BUNDLE_DIR") or os.environ.get("VTLS_V10_BUNDLE_ZIP")
    )
    if supplied is not None:
        path = Path(supplied).resolve()
        if path.is_file() and path.suffix.lower() == ".zip":
            return extract_bundle_zip(path)
        if path.is_dir():
            return path
        raise FileNotFoundError(f"Explicit bundle is unavailable: {path}")
    candidates: list[Path] = []

    # Default search inside repo root, then main repo root (if worktree)
    search_roots = [REPO_ROOT]
    main_root = discover_main_repo_root()
    if main_root is not None:
        search_roots.append(main_root)

    for base in search_roots:
        candidates.append(base / "staging/huy-step7-bundle-v10-003")
        candidates.append(base / "staging/huy-step7-bundle-v10-003/vtls-step7-bundle-v10-003.zip")
    candidates.append(HERE / "bundle")

    for cand in candidates:
        p = cand.resolve()
        if p.is_file() and p.suffix.lower() == ".zip":
            return extract_bundle_zip(p)
        if p.is_dir() and (p / "dataset/candidate_manifest.json").is_file():
            return p
    raise FileNotFoundError(
        "Không tìm thấy gói dữ liệu v10-003. Hãy truyền --bundle-dir hoặc đặt VTLS_V10_BUNDLE_DIR."
    )


def verify_bundle_pins(bundle_dir: Path, *, decoded=None) -> dict:
    """Verify pinned SHA-256 hashes and metadata for v10-candidate.3."""
    bundle_dir = bundle_dir.resolve()
    expected = CONFIG["pinned_sha256"]
    checked: dict[str, str] = {}
    for rel, digest in expected.items():
        path = (bundle_dir / rel).resolve()
        if not path.is_relative_to(bundle_dir) or not path.is_file():
            raise FileNotFoundError(f"Thiếu tệp bắt buộc trong bundle v10: {rel}")
        data = path.read_bytes()
        actual = hashlib.sha256(data).hexdigest()
        if actual != digest:
            raise ValueError(f"Sai SHA-256 cho {rel}: {actual} != {digest}")
        checked[rel] = actual
        if decoded is not None:
            decoded[rel] = json.loads(data)

    ds_sha_file = bundle_dir / "dataset/candidate_manifest.sha256"
    if ds_sha_file.is_file():
        rec = ds_sha_file.read_text(encoding="ascii").strip().split()[0]
        if rec != checked["dataset/candidate_manifest.json"]:
            raise ValueError("candidate_manifest.sha256 không khớp manifest")

    idx_sha_file = bundle_dir / "bm25/index_manifest.sha256"
    if idx_sha_file.is_file():
        rec = idx_sha_file.read_text(encoding="ascii").strip().split()[0]
        if rec != checked["bm25/index_manifest.json"]:
            raise ValueError("index_manifest.sha256 không khớp manifest")

    return checked


def verify_inventory(root: Path, manifest: dict, required=()) -> dict[str, bytes]:
    """Validate manifest entries and retain the exact executable bytes verified."""
    root = root.resolve()
    files = manifest.get("files")
    if not isinstance(files, dict) or not files or not set(required) <= files.keys():
        raise ValueError(f"Missing required inventory at {root}")
    code = {}
    for rel, meta in files.items():
        path = root / rel
        if not path.resolve().is_relative_to(root) or not path.is_file():
            raise FileNotFoundError(f"Missing or out-of-root inventory file: {path}")
        if path.stat().st_size != meta["size_bytes"]:
            raise ValueError(f"Wrong inventory size: {path}")
        if path.suffix == ".py":
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            code[rel] = data
        else:
            digest = sha256_file(path)
        if digest != meta["sha256"]:
            raise ValueError(f"Wrong inventory SHA-256: {path}")
    return code


def load_bundle_adapter(bundle: Path):
    """Use only pinned source bytes before the adapter can resolve imports."""
    decoded = {}
    pins = verify_bundle_pins(bundle, decoded=decoded)
    bc = bundle / "bm25"
    dc = bundle / "dataset"
    index = decoded["bm25/index_manifest.json"]
    dataset = decoded["dataset/candidate_manifest.json"]
    if (index["dataset_manifest_sha256"] != pins["dataset/candidate_manifest.json"]
            or index["documents"] != CONFIG["targets"]
            or dataset["targets"] != CONFIG["targets"]):
        raise ValueError("Bundle manifests disagree on dataset or membership")
    bm_code = verify_inventory(bc, index, ("adapter.py", "src/bm25_tokenizer.py"))
    ds_code = verify_inventory(dc, dataset, ("consumer.py", "target_frames.jsonl"))
    names = {"src", "src.bm25_tokenizer", "consumer", "adapter"}
    prior = {name: sys.modules.get(name) for name in names}
    origins = {name: getattr(module, "__vtls_bundle__", None) for name, module in prior.items() if module}
    if any(not origin for origin in origins.values()):
        raise RuntimeError("An unrelated module shadows an authenticated bundle import")

    def module(name, path, data):
        obj = ModuleType(name)
        obj.__file__ = str(path)
        obj.__vtls_bundle__ = bundle
        sys.modules[name] = obj
        exec(compile(data, str(path), "exec", dont_inherit=True), obj.__dict__)
        return obj

    try:
        package = ModuleType("src")
        package.__path__ = []
        package.__vtls_bundle__ = bundle
        sys.modules["src"] = package
        package.bm25_tokenizer = module("src.bm25_tokenizer", bc / "src/bm25_tokenizer.py",
                                       bm_code["src/bm25_tokenizer.py"])
        module("consumer", dc / "consumer.py", ds_code["consumer.py"])
        adapter = module("adapter", bc / "adapter.py", bm_code["adapter.py"])
    except Exception:
        for name, previous in prior.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous
        raise
    return adapter, pins


def map_source_counts_to_laws(source_counts: dict[str, int], mapping: list[dict]) -> tuple[dict[str, int], dict[str, str]]:
    """Map SRC-001..SRC-007 counts to law_id and verify exact consistency with mapping."""
    src_to_law = dict(CONFIG["source_to_law"])
    observed_src_to_law: dict[str, set[str]] = {}
    by_law: dict[str, int] = {}
    by_src: dict[str, int] = {}
    for row in mapping:
        sid = row["source_id"]
        lid = row["law_id"]
        observed_src_to_law.setdefault(sid, set()).add(lid)
        by_law[lid] = by_law.get(lid, 0) + 1
        by_src[sid] = by_src.get(sid, 0) + 1

    for sid, laws in observed_src_to_law.items():
        if len(laws) != 1:
            raise ValueError(f"Source {sid} maps to multiple laws: {laws}")
        law = next(iter(laws))
        if sid in src_to_law and src_to_law[sid] != law:
            raise ValueError(f"Source {sid} law mismatch: {law} != {src_to_law[sid]}")
        src_to_law[sid] = law

    if by_src != dict(source_counts):
        raise ValueError(f"source_counts mismatch: mapping={by_src} vs manifest={source_counts}")

    mapped_law_counts = {src_to_law[sid]: count for sid, count in source_counts.items()}
    if mapped_law_counts != by_law:
        raise ValueError(f"Mapped law_counts mismatch: {mapped_law_counts} vs {by_law}")
    return mapped_law_counts, src_to_law


def _find_hf_snapshot(roots: list[Path], repo_id: str, revision: str) -> Path | None:
    """Locate a HuggingFace model snapshot directory locally without hardcoding drives."""
    model_dir_name = "models--" + repo_id.replace("/", "--")
    for root in roots:
        if not root or not root.exists():
            continue
        candidates = [
            root / model_dir_name / "snapshots" / revision,
            root / "hub" / model_dir_name / "snapshots" / revision,
            root if root.name == revision and root.parent.name == "snapshots"
            and root.parent.parent.name == model_dir_name else Path(),
        ]
        for cand in candidates:
            if not cand or str(cand) == "." or not cand.is_dir():
                continue
            has_weights = any((cand / fn).is_file() for fn in ("model.safetensors", "pytorch_model.bin", "model.safetensors.index.json"))
            has_cfg = (cand / "config.json").is_file() and (
                (cand / "tokenizer.json").is_file() or (cand / "tokenizer_config.json").is_file()
            )
            resolved = cand.resolve()
            if (has_weights and has_cfg and resolved.name == revision
                    and resolved.parent.name == "snapshots"
                    and resolved.parent.parent.name == model_dir_name):
                return cand.resolve()
    return None


def resolve_model_caches(bundle_dir: Path) -> dict[str, Path | None]:
    """Discover local BGE-M3 and BGE-reranker-v2-m3 snapshots from env or repo-relative caches."""
    search_roots: list[Path] = []
    for env_key in ("VTLS_MODEL_CACHE", "HF_HUB_CACHE"):
        val = os.environ.get(env_key)
        if val:
            search_roots.append(Path(val))

    # Respect user HF_HOME only if it isn't the isolated empty runtime hf-home
    runtime_hf = (state_dir() / "hf-home").resolve()
    env_hf_home = os.environ.get("HF_HOME")
    if env_hf_home and Path(env_hf_home).resolve() != runtime_hf:
        search_roots.append(Path(env_hf_home))

    search_roots.append(bundle_dir / "hf-cache")

    repo_bases = [REPO_ROOT]
    main_root = discover_main_repo_root()
    if main_root is not None:
        repo_bases.append(main_root)

    for base in repo_bases:
        search_roots.extend([
            base / "staging/huy-hybrid-v6-qa-001/model-cache",
            base / "staging/qdrant-general-ranking-001/hf-reranker",
            base / ".model-cache-v10",
            base / ".model-cache-v9",
        ])

    user_hf = Path.home() / ".cache/huggingface"
    if user_hf.is_dir():
        search_roots.append(user_hf)

    dense_cfg = CONFIG["models"]
    dense_snap = _find_hf_snapshot(search_roots, dense_cfg["dense"], dense_cfg["dense_revision"])

    rerank_roots = list(search_roots)
    explicit_reranker = os.environ.get("VTLS_RERANKER_SNAPSHOT")
    if explicit_reranker:
        rerank_roots.insert(0, Path(explicit_reranker))
    reranker_snap = _find_hf_snapshot(rerank_roots, dense_cfg["reranker"], dense_cfg["reranker_revision"])

    return {
        "dense_snapshot": dense_snap,
        "reranker_snapshot": reranker_snap,
        "search_roots": [str(p) for p in search_roots if p.exists()],
    }
