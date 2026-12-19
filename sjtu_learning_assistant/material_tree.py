"""Build a deterministic, read-only Canvas material tree."""

from __future__ import annotations

from datetime import timezone
from pathlib import Path
from typing import Any

from sjtu_learning_assistant.material_classifier import (
    CATEGORY_LABELS,
    CATEGORY_ORDER,
    archive_folder_names,
    classify_material,
    is_known_category,
    load_module_signals,
    normalize_category,
    safe_folder_chain,
)


def _new_node(node_id: str, kind: str, name: str) -> dict[str, Any]:
    return {"id": node_id, "kind": kind, "name": name, "children": []}


IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"})
IMAGE_MEDIA_TYPES = frozenset(
    {"image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp"}
)
TEXT_EXTENSIONS = frozenset(
    {".txt", ".md", ".markdown", ".csv", ".json", ".log", ".yaml", ".yml"}
)
STRUCTURED_PREVIEW_EXTENSIONS = frozenset({".docx", ".pptx", ".xlsx", ".ipynb", ".zip"})


def material_preview_kind(filename: str, content_type: str | None = None) -> str | None:
    extension = Path(filename).suffix.casefold()
    media_type = (content_type or "").split(";", 1)[0].strip().casefold()
    if extension == ".pdf" or media_type == "application/pdf":
        return "pdf"
    if extension in IMAGE_EXTENSIONS or media_type in IMAGE_MEDIA_TYPES:
        return "image"
    if extension in TEXT_EXTENSIONS or media_type.startswith("text/") or media_type == "application/json":
        return "text"
    if extension in STRUCTURED_PREVIEW_EXTENSIONS:
        return "structured"
    return None


def material_placement(
    file: Any,
    folder_by_id: dict[int, Any],
    module_signals: dict[int, tuple[tuple[str, ...], tuple[str, ...]]],
    *, use_ai_category: bool = True,
) -> tuple[str, tuple[Any, ...], bool]:
    """Return the exact category/folder placement shared by tree and cloud backup."""
    canvas_chain = safe_folder_chain(file.folder_id, folder_by_id)
    module_names, module_item_names = module_signals.get(file.id, ((), ()))
    rule_category = classify_material(
        module_names=module_names,
        module_item_names=module_item_names,
        folder_names=[folder.name for folder in reversed(canvas_chain)],
        filename=file.display_name or file.filename or "无名文件",
    )
    automatic_category = (
        normalize_category(file.ai_category)
        if use_ai_category and is_known_category(file.ai_category)
        else rule_category
    )
    manual_override = bool(
        file.manual_override and is_known_category(file.manual_category)
    )
    category = (
        normalize_category(file.manual_category)
        if manual_override
        else automatic_category
    )
    if manual_override and file.manual_folder_id is not None:
        manual_folder = folder_by_id.get(file.manual_folder_id)
        chain = (
            safe_folder_chain(file.manual_folder_id, folder_by_id)
            if manual_folder is not None and manual_folder.course_id == file.course_id
            else ()
        )
    else:
        chain = () if manual_override else canvas_chain
    return category, archive_folder_names(category, chain), manual_override


def build_material_tree(session: Any, course_ids: set[int] | None = None, *, organize_by_category: bool = True) -> dict[str, Any]:
    """Build semester → course → category → Canvas folders → files."""
    from sqlalchemy import select

    from sjtu_learning_assistant.models import Course, CourseFile, CourseFolder

    courses = list(
        session.scalars(
            select(Course).where(*(() if course_ids is None else (Course.id.in_(course_ids),))).order_by(Course.term_name.desc(), Course.name.asc())
        ).all()
    )
    files = list(
        session.scalars(select(CourseFile).where(CourseFile.is_active.is_(True))).all()
    )
    folders = list(
        session.scalars(
            select(CourseFolder).where(CourseFolder.is_active.is_(True))
        ).all()
    )

    course_by_id = {course.id: course for course in courses}
    folder_by_id = {folder.id: folder for folder in folders}
    module_signals = load_module_signals(session)

    roots: list[dict[str, Any]] = []
    term_nodes: dict[str, dict[str, Any]] = {}
    course_nodes: dict[int, dict[str, Any]] = {}
    category_nodes: dict[tuple[int, str], dict[str, Any]] = {}

    for course in courses:
        from sjtu_learning_assistant.course_scope import term_identity
        term, label = term_identity(course.raw_data or {}, course.term_name)
        if term == "unknown" or label.strip() == "未识别学期":
            continue
        if term not in term_nodes:
            term_nodes[term] = _new_node(term, "term", label)
            roots.append(term_nodes[term])
        course_node = _new_node(f"course:{course.source_id}", "course", course.name)
        course_node["course_id"] = course.source_id
        term_nodes[term]["children"].append(course_node)
        course_nodes[course.id] = course_node
        for category in CATEGORY_ORDER if organize_by_category else ():
            node = _new_node(
                f"category:{course.source_id}:{category}",
                "category",
                CATEGORY_LABELS[category],
            )
            node["category"] = category
            node["course_id"] = course.source_id
            course_node["children"].append(node)
            category_nodes[(course.id, category)] = node

    seen_source_ids: set[str] = set()
    ordered_files = sorted(
        files,
        key=lambda item: (
            course_by_id[item.course_id].name.casefold()
            if item.course_id in course_by_id
            else "",
            (item.display_name or item.filename or "").casefold(),
            item.id,
        ),
    )
    for file in ordered_files:
        if file.source_id in seen_source_ids or file.course_id not in course_nodes:
            continue
        seen_source_ids.add(file.source_id)
        category, chain, manual_override = material_placement(
            file, folder_by_id, module_signals, use_ai_category=organize_by_category
        )
        if not organize_by_category and not manual_override:
            chain = safe_folder_chain(file.folder_id, folder_by_id)
            parent = course_nodes[file.course_id]
            folder_category = "other"
        else:
            key = (file.course_id, category)
            if key not in category_nodes:
                parent = _new_node(f"category:{course_by_id[file.course_id].source_id}:{category}", "category", CATEGORY_LABELS[category])
                parent.update(category=category, course_id=course_by_id[file.course_id].source_id)
                course_nodes[file.course_id]["children"].append(parent)
                category_nodes[key] = parent
            parent = category_nodes[key]
            folder_category = category
        for folder in chain:
            node_id = f"folder:{file.course_id}:{folder_category}:{folder.id}"
            existing = next(
                (node for node in parent["children"] if node["id"] == node_id), None
            )
            if existing is None:
                existing = _new_node(node_id, "folder", folder.name)
                existing["position"] = folder.position
                existing["course_id"] = course_by_id[file.course_id].source_id
                existing["category"] = folder_category
                parent["children"].append(existing)
            parent = existing
        cloud_ready = bool(
            file.cloud_path
            and file.cloud_size is not None
            and file.cloud_backed_up_at is not None
        )
        preview_kind = material_preview_kind(
            file.display_name or file.filename or "无名文件", file.content_type
        )
        parent["children"].append(
            {
                "id": f"file:{file.source_id}",
                "kind": "file",
                "name": file.display_name or file.filename or "无名文件",
                "source_id": file.source_id,
                "course_id": course_by_id[file.course_id].source_id,
                "category": category,
                "manual_override": manual_override,
                "size": file.size,
                "updated_at": file.source_updated_at.replace(
                    tzinfo=file.source_updated_at.tzinfo or timezone.utc
                ).isoformat()
                if file.source_updated_at
                else None,
                "download_status": file.download_status,
                "local_path": file.local_path,
                "cloud_path": file.cloud_path,
                "cloud_status": "cloud" if cloud_ready else None,
                "cloud_ready": cloud_ready,
                "can_preview": preview_kind is not None
                and (bool(file.local_path) or cloud_ready),
                "can_open": bool(file.local_path) or cloud_ready,
            }
        )

    def sort_node(node: dict[str, Any]) -> None:
        for child in node.get("children", []):
            sort_node(child)
        if node.get("kind") not in {"root", "term", "course"}:
            node.get("children", []).sort(
                key=lambda child: (
                    0 if child["kind"] == "folder" else 1,
                    child.get("position")
                    if child.get("position") is not None
                    else 10**9,
                    child["name"].casefold(),
                )
            )

    for root in roots:
        sort_node(root)
    return {
        "root": {"id": "root", "kind": "root", "name": "全部资料", "children": roots},
        "categories": [
            {"id": key, "label": label} for key, label in CATEGORY_LABELS.items()
        ],
        "download_statuses": ["all", "downloaded", "cloud_only", "pending", "failed"],
    }
