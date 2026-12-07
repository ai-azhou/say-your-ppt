"""Copy original image bytes and index vector shapes from slides, layouts and masters."""

from collections import defaultdict
import hashlib
from pathlib import Path, PurePosixPath
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (arg_parser, clipped_area, read_structure, run_cli,
                     shape_texts, stage_outputs, write_json)
from _ooxml import Package
from read_pptx import inspect


def extract(path, output, structure=None):
    structure = structure or inspect(path)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != structure["sha256"]:
            raise ValueError("结构文件和输入 PPT 的哈希不同")
    width, height = structure["size_in"]["width"], structure["size_in"]["height"]
    links, unavailable, vectors = defaultdict(list), defaultdict(list), []
    slides_by_scope = defaultdict(list)
    backgrounds_by_scope = defaultdict(list)
    for slide in structure["slides"]:
        if slide["show_master_shapes"]:
            for key in ("master_part", "layout_part"):
                slides_by_scope[slide[key]].append(slide["index"])
        if slide["effective_background"]:
            backgrounds_by_scope[slide["effective_background"]["origin"]["part"]].append(slide["index"])

    def record(images, location):
        for image in images:
            use = {**location, "representation": image["representation"]}
            (unavailable if image["external"] else links)[image["part"]].append(use)

    def scope_assets(scope, level):
        part = scope["part"]
        page = scope.get("index")
        indexes = [page] if page is not None else slides_by_scope[part]
        location = {"scope": level, "part": part, "page": page, "used_pages": indexes, "on_master": level == "master"}
        bg = scope["background"]
        if bg and bg["type"] == "image":
            record(bg["images"], {**location, "used_pages": backgrounds_by_scope[part],
                                   "placement": "background", "coverage": 1.0, "full_page": True})
        for shape in scope["shapes"]:
            box = shape["box_in"]
            coverage = clipped_area(box, width, height) / (width * height) if box else None
            use = {
                **location, "shape_id": shape["overlay_id"], "shape_name": shape["name"], "box_in": box,
                "used_pages": [] if shape["hidden"] or (level != "slide" and shape["placeholder"]) else indexes,
                "coverage": round(coverage, 4) if coverage is not None else None,
                "full_page": coverage >= 0.95 if coverage is not None else None,
            }
            if shape.get("picture"):
                picture = shape["picture"]
                record(picture["images"], {**use, "placement": "picture", "crop": picture["crop"]})
            if shape["fill"] and shape["fill"]["type"] == "image":
                record(shape["fill"]["images"], {**use, "placement": "shape_fill"})
            if shape.get("chart"):
                record(shape["chart"].get("images", []), {**use, "placement": "chart_image"})
            if (shape["xml_type"] in ("sp", "cxnSp") and shape["geometry"]) or shape["kind"] == "line":
                has_text = any(block["text"].strip() for block in shape_texts(shape))
                category = ("placeholder" if shape["placeholder"] else "content_frame"
                            if has_text or shape["kind"] == "text" else "decoration_candidate")
                vectors.append({**use, "geometry": shape["geometry"], "rotation_deg": shape["rotation_deg"],
                                "corners_in": shape["corners_in"], "fill": shape["fill"], "line": shape["line"],
                                "has_text": has_text, "candidate_role": category})

    for level, key in (("master", "masters"), ("layout", "layouts"), ("slide", "slides")):
        for scope in structure[key]:
            scope_assets(scope, level)
    copied = []
    skipped = [{"part": part, "reason": "external_reference", "uses": uses} for part, uses in sorted(unavailable.items())]
    physical = set()
    with Package(path) as package:
        for part, uses in sorted(links.items()):
            if part not in package.names:
                skipped.append({"part": part, "reason": "missing_part", "uses": uses})
                continue
            data = package.read(part)
            file = PurePosixPath(part).name
            filename = file
            index = 1
            while filename.casefold() in physical:
                filename = f"{index}-{file}"
                index += 1
            physical.add(filename.casefold())
            (output / filename).write_bytes(data)
            copied.append({"part": part, "file": f"assets/{filename}", "bytes": len(data),
                           "sha256": hashlib.sha256(data).hexdigest(), "uses": uses,
                           "used_pages": sorted({page for usage in uses for page in usage["used_pages"]})})
    return {"schema": "ppt-lapian/assets/0.1", "file": structure["file"],
            "assets": copied, "vector_shapes": vectors, "unavailable": skipped}


def main(args):
    structure = read_structure(args.structure) if args.structure else None
    with stage_outputs(args.out, ("assets", "assets.json")) as folder:
        target = folder / "assets"
        target.mkdir()
        write_json(folder / "assets.json", extract(args.input, target, structure))


if __name__ == "__main__":
    parser = arg_parser("按包内路径原样取出图片、矢量，并登记使用页与形状外观。", "原件 PPTX 或 POTX")
    parser.add_argument("--structure", type=Path, help="可复用同一 PPT 的 structure.json，省去重复解析。")
    sys.exit(run_cli(parser, main))
