"""Normalization envelope for all 5 v10-candidate.4 record types and safe image resolution."""
from __future__ import annotations

import hashlib
import json
import re
import stat
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import HTTPException

IMAGE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.png$")


def _image_path(value):
    if not isinstance(value, str) or any(char in value for char in "\\:\x00"):
        return None
    path = PurePosixPath(value)
    if (path.as_posix() != value or len(path.parts) < 2 or path.parts[0] != "images"
            or ".." in path.parts or not IMAGE_NAME_RE.fullmatch(path.name)):
        return None
    return path


def _schema(names, **nested):
    return dict.fromkeys(names.split()) | nested


def _select(value, schema):
    """Project known fields. A scalar field can also contain arrays of scalars."""
    if isinstance(value, list):
        return [_select(item, schema) for item in value]
    if isinstance(value, dict):
        return {key: _select(value[key], child) for key, child in (schema or {}).items() if key in value}
    return value


def _record_view(record):
    selected = _select(record, RECORD)
    if isinstance(selected.get("source_proof"), str):
        selected["source_proof"] = _select(json.loads(selected["source_proof"]), PROOF_ENTRY)
    return selected


LOCATOR = _schema("format part paragraph_index xpath page page_start page_end width height bbox "
                  "bbox_pdf_top_origin cell_id region_id block_index line_start line_end")
PROOF = _schema("use ordinal file_id extraction_id span_id raw_sha256 text_sha256 quote_sha256 "
                "offset_space quote char_start char_end bbox bbox_pdf_top_origin source_pdf_sha256 "
                "page page_start page_end cell_id region_id download_url",
                locator=LOCATOR)
PROOF_ENTRY = PROOF | _schema("", original_locator=PROOF, package_locator=PROOF)
CONTEXT = _schema("unit_id chunk_id context_order context_role field_name char_start char_end "
                  "text_original title citation_path canonical_path law_id",
                  source_locator=LOCATOR, source_proofs=PROOF_ENTRY)
READ = _schema("unit_id", unit=CONTEXT, source_proofs=PROOF_ENTRY)
BINDING = _schema("dependency_id reason required unit_ids")
GAZETTE = _schema("file_id_end file_id_start part_end part_start pdf_page_end pdf_page_start "
                  "printed_page_end printed_page_start")
FORM_WINDOW = _schema("form scope status effective_from effective_to effective_through "
                      "label basis applies_at_snapshot text title", locator=LOCATOR)
TEMPORAL = _schema("basis effective_through excluded_form_effective_from excluded_forms forms "
                   "original_row_indexes_excluded original_row_indexes_included rendering snapshot_date source_page",
                   segments=FORM_WINDOW, form_windows=FORM_WINDOW)
CELL = _schema("cell_id row column row_span col_span page bbox text table_id source_pdf_sha256 cell_proof_verified",
               source_slices=PROOF)
RECORD = _schema("record_id record_type law_id citation_path text_original context_text source_original "
                 "title annex sign_codes sign_names group_heading heading_text headers conditions_and_notes "
                 "source_id unit_id snapshot_warning_flag snapshot_warning_note content_sha256 "
                 "file_id extraction_id table_id policy_version source_pdf derived_text",
                 cells=CELL, source_proofs=PROOF_ENTRY, source_proof=PROOF_ENTRY, contexts=CONTEXT,
                 source_record=_schema("text_original context_text citation_path law_id", source_proofs=PROOF_ENTRY))
SOURCE_LINK = _schema("use href file position raw_sha256 quote_sha256 span_id text char_start char_end "
                      "file_id extraction_id label citation_path format", locator=LOCATOR)
TABLE_VIEW = _schema("policy table_id table_category page header_row_count headers header_cell_ids merged_grid "
                     "merged_grid_cell_ids units_detected conditions_and_notes source_original derived_text",
                     grid_rows=_schema("text cell_id row column row_span col_span is_header page"))


def _build_table_view(record: dict[str, Any]) -> dict[str, Any]:
    """Normalize table-retrieval.v1 across all policies (TT35 v10-003, snapshot row, training row, TT38)."""
    cells = record.get("cells") or []
    cells_by_id = {c["cell_id"]: c for c in cells if isinstance(c, dict) and c.get("cell_id")}
    policy = record.get("policy") or record.get("policy_version") or ""

    headers = list(record.get("headers") or [])
    header_cell_ids = list(record.get("header_cell_ids") or [])
    merged_grid = [list(row) for row in (record.get("merged_grid") or [])]
    merged_grid_cell_ids = [list(row) for row in (record.get("merged_grid_cell_ids") or [])]

    # Case 1: v10-003 tt35-p2-domain-table-cell-proof.v1 — headers/merged_grid already hold text,
    # and header_cell_ids/merged_grid_cell_ids link back to cells_by_id.
    # Case 2: tt35-xxiv-snapshot-row-selection.v1 (e.g. tr_c5aaaafa...) — merged_grid still contains rg_* IDs.
    if merged_grid and not merged_grid_cell_ids:
        looks_like_ids = any(
            isinstance(val, str) and val in cells_by_id
            for row in merged_grid
            for val in row
        )
        if looks_like_ids:
            merged_grid_cell_ids = [list(row) for row in merged_grid]
            merged_grid = [
                [cells_by_id[cid].get("text", "") if cid in cells_by_id else cid for cid in row]
                for row in merged_grid_cell_ids
            ]

    if headers and not header_cell_ids:
        if all(isinstance(val, str) and val in cells_by_id for val in headers):
            header_cell_ids = list(headers)
            headers = [cells_by_id[cid].get("text", "") for cid in header_cell_ids]

    # Case 3: tt35-training-table-row.v1 or source-cell-owner.v1 — build grid from cells by (row, column)
    if not merged_grid and cells:
        row_indices = sorted({int(c["row"]) for c in cells if "row" in c})
        col_indices = sorted({int(c["column"]) for c in cells if "column" in c})
        by_rc = {(int(c["row"]), int(c["column"])): c for c in cells if "row" in c and "column" in c}
        for r_idx in row_indices:
            text_row = []
            id_row = []
            for c_idx in col_indices:
                cell = by_rc.get((r_idx, c_idx))
                text_row.append(cell.get("text", "") if cell else "")
                id_row.append(cell.get("cell_id", "") if cell else "")
            merged_grid.append(text_row)
            merged_grid_cell_ids.append(id_row)
        if not headers and row_indices:
            raw_rows = record.get("rows")
            first_data_row = min(
                (r["row"] for r in raw_rows if isinstance(r, dict) and "row" in r),
                default=row_indices[0] + 1,
            )
            if row_indices[0] < first_data_row:
                headers = list(merged_grid[0])
                header_cell_ids = list(merged_grid_cell_ids[0])

    # Build rich cell-grid metadata including spans & bounding boxes
    grid_rows: list[list[dict[str, Any]]] = []
    raw_rows = record.get("rows")
    if isinstance(raw_rows, list) and raw_rows and all(isinstance(r, dict) and "row" in r for r in raw_rows):
        first_data_row = min(int(r["row"]) for r in raw_rows)
        header_row_count = sum(1 for r in sorted({int(c["row"]) for c in cells}) if r < first_data_row)
    else:
        header_row_count = int(record.get("header_row_count") or (1 if headers else 0))

    if merged_grid:
        for r_i, text_row in enumerate(merged_grid):
            id_row = merged_grid_cell_ids[r_i] if r_i < len(merged_grid_cell_ids) else []
            out_row: list[dict[str, Any]] = []
            for c_i, cell_text in enumerate(text_row):
                cid = id_row[c_i] if c_i < len(id_row) else None
                cell_obj = cells_by_id.get(cid) if cid else None
                out_row.append({
                    "text": cell_text if cell_text != "" or not cell_obj else cell_obj.get("text", ""),
                    "cell_id": cid,
                    "row": cell_obj.get("row", r_i) if cell_obj else r_i,
                    "column": cell_obj.get("column", c_i) if cell_obj else c_i,
                    "row_span": int(cell_obj.get("row_span") or 1) if cell_obj else 1,
                    "col_span": int(cell_obj.get("col_span") or 1) if cell_obj else 1,
                    "is_header": r_i < header_row_count,
                    "page": cell_obj.get("page") if cell_obj else record.get("page"),
                })
            grid_rows.append(out_row)

    units_detected = list(record.get("units_detected") or [])
    if not units_detected and record.get("column_paths"):
        units_detected = list(record["column_paths"])

    return {
        "policy": policy,
        "table_id": record.get("table_id"),
        "table_category": record.get("table_category"),
        "page": record.get("page"),
        "header_row_count": header_row_count,
        "headers": headers,
        "header_cell_ids": header_cell_ids,
        "merged_grid": merged_grid,
        "merged_grid_cell_ids": merged_grid_cell_ids,
        "grid_rows": grid_rows,
        "units_detected": units_detected,
        "conditions_and_notes": list(record.get("conditions_and_notes") or []),
        "source_original": record.get("source_original"),
        "derived_text": record.get("derived_text"),
    }


def _build_linked_images(record_id: str, raw_images: list[dict[str, Any]]) -> list[dict[str, Any]]:
    images: list[dict[str, Any]] = []
    for img in raw_images or []:
        rel = _image_path(img.get("package_image_relpath"))
        if rel is None or not re.fullmatch(r"[a-f0-9]{64}", img.get("image_sha256") or ""):
            continue
        image_name = rel.name
        images.append({
            "figure_id": img.get("figure_id"),
            "figure_code": img.get("figure_code"),
            "caption": img.get("caption"),
            "gazette_part": img.get("gazette_part"),
            "pdf_page": img.get("pdf_page"),
            "bbox_pdf_top_origin": img.get("bbox_pdf_top_origin"),
            "image_sha256": img.get("image_sha256"),
            "package_image_relpath": rel.as_posix(),
            "image_name": image_name,
            "image_url": f"/api/images/{record_id}/{image_name}",
        })
    return images


def build_v10_envelope(
    detail: dict[str, Any],
    mapping_entry: dict[str, Any],
    source_links: list[dict[str, Any]],
) -> dict[str, Any]:
    """Normalize Consumer.read() output into a unified, UI- and API-ready v10 envelope."""
    record_id = detail["record_id"]
    record_type = detail["record_type"]
    record = detail["record"]
    required_read = detail.get("required_read") or {}
    contexts = _select(required_read.get("supporting_records") or record.get("contexts") or [], CONTEXT)
    unit_reads = _select(required_read.get("unit_reads") or [], READ)
    bindings = _select(required_read.get("bindings") or [], BINDING)
    temporal = _select(detail.get("temporal_split_note"), TEMPORAL)
    linked_images = _build_linked_images(record_id, detail.get("linked_images") or [])

    # Normalize primary original text across all 5 record types
    if record_type == "source-retrieval.v1":
        src_rec = record.get("source_record") or {}
        text_original = record.get("text_original") or src_rec.get("text_original") or record.get("text_for_search") or ""
    elif record_type == "table-retrieval.v1":
        text_original = record.get("source_original") or record.get("derived_text") or record.get("text_for_search") or ""
    else:
        text_original = record.get("text_original") or record.get("text_for_search") or ""

    normalized_detail: dict[str, Any] = {
        "record_id": record_id,
        "record_type": record_type,
        "source_id": detail.get("source_id") or mapping_entry.get("source_id"),
        "law_id": detail.get("law_id") or mapping_entry.get("law_id"),
        "unit_id": detail.get("unit_id") or mapping_entry.get("unit_id"),
        "citation_path": detail.get("citation_path") or mapping_entry.get("citation_path"),
        "snapshot_date": detail.get("snapshot_date", "2025-01-01"),
        "snapshot_warning_flag": detail.get("snapshot_warning_flag", ""),
        "snapshot_warning_note": detail.get("snapshot_warning_note", ""),
        "dataset_version": detail.get("dataset_version"),
        "experimental": True,
        "release_eligible": False,
        "applicability": "pending_review",
        "legal_verified": bool(detail.get("legal_verified", False)),
        "membership": {
            "record_id": record_id,
            "record_type": record_type,
            "source_id": detail.get("source_id") or mapping_entry.get("source_id"),
            "law_id": detail.get("law_id") or mapping_entry.get("law_id"),
            "unit_id": detail.get("unit_id") or mapping_entry.get("unit_id"),
            "citation_path": detail.get("citation_path") or mapping_entry.get("citation_path"),
            "snapshot_date": detail.get("snapshot_date", "2025-01-01"),
        },
        "text_original": text_original,
        "contexts": contexts,
        "required_read": {
            "unit_reads": unit_reads,
            "supporting_records": contexts,
            "bindings": bindings,
        },
        "source_proofs": _select(detail.get("source_proofs") or [], PROOF_ENTRY),
        "linked_images": linked_images,
        "temporal_split_note": temporal,
        "technical_admission": _select(detail.get("technical_admission") or {}, _schema("origin adapter_version")),
        "structural_ancestor_ids": detail.get("structural_ancestor_ids") or [],
        "record": _record_view(record),
    }

    if record_type == "table-retrieval.v1":
        normalized_detail["table_view"] = _select(_build_table_view(record), TABLE_VIEW)
    elif record_type == "qcvn-sign-entry.v1":
        normalized_detail["sign_view"] = {
            "entry_code": record.get("entry_code"),
            "entry_type": record.get("entry_type"),
            "annex": record.get("annex"),
            "group_heading": record.get("group_heading"),
            "heading_text": record.get("heading_text"),
            "sign_codes": list(record.get("sign_codes") or []),
            "sign_names": list(record.get("sign_names") or []),
            "gazette_locator": _select(record.get("gazette_locator"), GAZETTE),
            "linked_images": linked_images,
        }
    elif record_type == "annex-structured-rule.v1":
        normalized_detail["annex_view"] = {
            "annex_marker": record.get("annex_marker"),
            "rule_id": record.get("rule_id"),
            "rule_category": record.get("rule_category"),
            "title": record.get("title"),
            "pages": list(record.get("pages") or []),
            "units_detected": list(record.get("units_detected") or []),
        }

    return {
        "envelope_version": "v10-envelope.v1",
        "record_id": record_id,
        "record_type": record_type,
        "dataset_response": normalized_detail,
        "contexts": contexts,
        "required_read": normalized_detail["required_read"],
        "source_proofs": normalized_detail["source_proofs"],
        "linked_images": linked_images,
        "temporal_split_note": temporal,
        "table_view": normalized_detail.get("table_view"),
        "sign_view": normalized_detail.get("sign_view"),
        "annex_view": normalized_detail.get("annex_view"),
        "source_links": _select(source_links, SOURCE_LINK),
    }


def resolve_allowed_image(
    dataset_root: Path,
    detail: dict[str, Any],
    record_id: str,
    image_name: str,
) -> tuple[bytes, dict[str, Any]]:
    """Read once, authenticate the returned buffer and disallow filesystem aliases."""
    if (
        not image_name
        or "/" in image_name
        or "\\" in image_name
        or ".." in image_name
        or "\x00" in image_name
        or not IMAGE_NAME_RE.fullmatch(image_name)
    ):
        raise HTTPException(400, detail={"code": "INVALID_IMAGE_NAME", "message": "Tên tệp ảnh không hợp lệ."})

    if detail.get("record_id") != record_id:
        raise HTTPException(403, detail={"code": "IMAGE_NOT_ALLOWED", "message": "Ảnh không thuộc danh sách liên kết của bản ghi."})
    allowed = [(path, img) for img in detail.get("linked_images", ())
               if (path := _image_path(img.get("package_image_relpath"))) and path.name == image_name]
    if len(allowed) != 1:
        raise HTTPException(403, detail={"code": "IMAGE_NOT_ALLOWED"})
    path, match = allowed[0]
    expected_sha = match.get("image_sha256")
    if not re.fullmatch(r"[a-f0-9]{64}", expected_sha or ""):
        raise HTTPException(409, detail={"code": "IMAGE_CHECKSUM_MISMATCH"})
    root = dataset_root.absolute()
    candidate = root.joinpath(*path.parts)
    try:
        for component in (*reversed(candidate.parents), candidate):
            metadata = component.lstat()
            reparse = getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            if stat.S_ISLNK(metadata.st_mode) or reparse:
                raise HTTPException(403, detail={"code": "IMAGE_PATH_BLOCKED"})
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(root / "images") or not stat.S_ISREG(metadata.st_mode):
            raise HTTPException(403, detail={"code": "IMAGE_PATH_BLOCKED"})
        content = candidate.read_bytes()
    except FileNotFoundError as exc:
        raise HTTPException(404, detail={"code": "IMAGE_NOT_FOUND"}) from exc
    if not content.startswith(b"\x89PNG\r\n\x1a\n") or hashlib.sha256(content).hexdigest() != expected_sha:
        raise HTTPException(409, detail={"code": "IMAGE_CHECKSUM_MISMATCH"})
    return content, match
