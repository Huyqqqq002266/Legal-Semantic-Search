"""Load only the sealed BM25 package and delegate retrieval and full-read."""
import hashlib
import importlib
from io import BytesIO
import json
import logging
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import RLock
from zipfile import ZipFile


PINS = Path(__file__).with_name("bundle.json")


class BundleError(Exception):
    """A package error that can be displayed in the demo."""


def digest(content):
    return hashlib.sha256(content).hexdigest()


def verified_zip(path, expected):
    if path is None or not path.is_file():
        raise BundleError("Thiếu ZIP BM25 v2. Hãy đặt VTLS_BM25_ZIP theo Quickstart.")
    content = path.read_bytes()
    if digest(content) != expected["zip_sha256"]:
        raise BundleError("SHA-256 của ZIP không khớp gói BM25 v2 đã ghim.")
    sidecar = path.with_suffix(path.suffix + ".sha256")
    if not sidecar.is_file():
        raise BundleError("Thiếu tệp .sha256 đi kèm ZIP BM25 v2.")
    if sidecar.read_text(encoding="ascii").split() != [expected["zip_sha256"], expected["zip_name"]]:
        raise BundleError("Nội dung tệp .sha256 không khớp binding của ZIP BM25 v2.")
    return content


def unpack_index(content, cache, zip_sha):
    index = cache / f"bm25-{zip_sha[:16]}"
    if index.exists():
        return index
    cache.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="unpack-", dir=cache) as temp:
        stage = Path(temp).resolve()
        with ZipFile(BytesIO(content)) as archive:
            members = archive.namelist()
            if len(set(members)) != len(members) or any(
                not member.startswith("bm25/") or "\\" in member
                or not (stage / member).resolve().is_relative_to(stage)
                for member in members
            ):
                raise BundleError("ZIP BM25 v2 chứa đường dẫn không hợp lệ.")
            archive.extractall(stage)
        try:
            (stage / "bm25").rename(index)
        except FileExistsError:
            # Another Streamlit session published the same pinned package.
            pass
    return index


def read_manifest(path, label):
    if not path.is_file():
        raise BundleError(f"Thiếu manifest {label} trong thư mục giải nén.")
    blob = path.read_bytes()
    try:
        return json.loads(blob), digest(blob)
    except (TypeError, ValueError) as exc:
        raise BundleError(f"Manifest {label} không phải JSON hợp lệ.") from exc


def check_binding(index, expected):
    manifest, index_sha = read_manifest(index / "index_manifest.json", "index")
    dataset, dataset_sha = read_manifest(index / "dataset/dataset_manifest.json", "dataset")
    if manifest.get("index_version") != expected["index_version"]:
        raise BundleError("Phiên bản index không đúng BM25 v2 đã ghim.")
    if (manifest.get("dataset_version") != expected["dataset_version"]
            or dataset.get("dataset_version") != expected["dataset_version"]):
        raise BundleError("Phiên bản dataset không đúng candidate v6 đã ghim.")
    if index_sha != expected["index_manifest_sha256"]:
        raise BundleError("SHA-256 manifest index không khớp bản đã ghim.")
    if dataset_sha != expected["dataset_manifest_sha256"] or manifest["dataset_manifest_sha256"] != dataset_sha:
        raise BundleError("SHA-256 hoặc binding manifest dataset không khớp bản đã ghim.")
    if manifest["documents"] != expected["target_count"] or manifest["snapshot_date"] != expected["snapshot_date"]:
        raise BundleError("Số target hoặc snapshot khác cấu hình demo.")
    # Verify the producer's sealed inventory before importing any packaged Python.
    # This covers transitive imports and the v6 consumer; load_index checks it again.
    for item in manifest["files"]:
        path = (index / item["path"]).resolve()
        if (not path.is_relative_to(index) or not path.is_file()
                or path.stat().st_size != item["size_bytes"]
                or digest(path.read_bytes()) != item["sha256"]):
            raise BundleError(f"Tệp trong gói BM25 v2 sai SHA-256 hoặc bị thiếu: {item['path']}.")


def load_adapter(index):
    module_name = "src.subset_bm25_v6"
    for name, module in tuple(sys.modules.items()):
        if name == "src" or name.startswith("src."):
            path = getattr(module, "__file__", None)
            if not path or not Path(path).resolve().is_relative_to(index):
                raise BundleError("Runtime đã nạp một gói src khác. Hãy khởi động lại demo.")
    if str(index) not in sys.path:
        sys.path.insert(0, str(index))
    adapter = importlib.import_module(module_name)
    if Path(adapter.__file__).resolve() != index / "src/subset_bm25_v6.py":
        raise BundleError("Loader BM25 v6 nằm ngoài gói đã niêm phong.")
    return adapter


class Backend:
    def __init__(self, adapter, state):
        self.adapter = adapter
        self.state = state
        self.lock = RLock()

    @property
    def target_count(self):
        return len(self.state["mapping"])

    def search(self, query, top_k):
        with self.lock:
            return self.adapter.search_loaded(self.state, query, top_k)

    def read(self, record_id):
        with self.lock:
            return self.adapter.read_loaded(self.state, record_id)


def load_backend(zip_ref, cache_ref):
    expected = json.loads(PINS.read_text(encoding="utf-8"))
    try:
        path = Path(zip_ref).resolve() if zip_ref else None
        content = verified_zip(path, expected)
        index = unpack_index(content, Path(cache_ref).resolve(), expected["zip_sha256"])
        check_binding(index, expected)
        adapter = load_adapter(index)
        backend = Backend(adapter, adapter.load_index(index))
        if backend.target_count != expected["target_count"]:
            raise BundleError("Index đã nạp không có đúng 139 target.")
        return backend
    except BundleError:
        raise
    except Exception as exc:
        logging.getLogger(__name__).exception("Unable to load sealed BM25 v6")
        raise BundleError("Không xác thực được gói BM25 v2. Kiểm tra thư mục cache và môi trường Python theo Quickstart.") from exc
