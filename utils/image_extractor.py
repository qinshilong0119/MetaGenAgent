from __future__ import annotations

import base64
import os
import re
import shutil
from typing import Dict, List, Tuple

try:
    import fitz
except ImportError:  # pragma: no cover - exercised only when PyMuPDF is absent
    fitz = None


# ============================================================
# Embedded-image fallback 阈值
# ============================================================
# 仅当 caption 驱动找不到任何 figure 时才走这条路
MIN_IMAGE_WIDTH = 100
MIN_IMAGE_HEIGHT = 100
MIN_IMAGE_AREA = 15000

# 图片合并阈值：两个图片矩形的距离小于此值时，认为属于同一个 figure，合并后一起渲染
MERGE_DISTANCE_THRESHOLD = 50

# Caption 检测：figure 区域上下安全边距
CAPTION_FIGURE_GAP_TOP = 5     # 紧贴 caption 上方留 5pt 不渲染
PAGE_TOP_MARGIN = 30           # 栏顶起始 Y
MIN_FIGURE_HEIGHT = 50         # 图区高度不足 50pt 直接跳过

# Full-width caption 阈值：caption 横跨页面 > 此比例 → 视为全宽 figure
FULL_WIDTH_CAPTION_RATIO = 0.6


class ImageExtractor:
    """Utility helpers for extracting and ranking images from PDFs."""

    # ------------------------------------------------------------------
    # 入口：caption 驱动 (primary) + embedded-image (fallback)
    # ------------------------------------------------------------------

    @staticmethod
    def extract_images_from_pdf(pdf_path: str, save_dir: str = "extracted_images") -> List[Dict]:
        """
        从 PDF 中提取 figures。

        策略：
        1. 主路径——caption 驱动：搜 "Fig. N." 字幕坐标 → 上方同栏区域作为 figure，
           整块渲染（矢量+栅格混合都拿得到）。
        2. 兜底——embedded-image 提取：当 caption 没找到任何匹配时启用，
           扫描 page.get_images() 找嵌入位图，过滤后渲染（漏矢量图）。
        """
        if fitz is None:
            raise RuntimeError("PyMuPDF is required for PDF image extraction")
        os.makedirs(save_dir, exist_ok=True)

        pdf_filename = os.path.splitext(os.path.basename(pdf_path))[0]
        if len(pdf_filename) > 50:
            pdf_filename = pdf_filename[:50]

        subdir = os.path.join(save_dir, pdf_filename)
        os.makedirs(subdir, exist_ok=True)

        print(f"Creating image output folder for {pdf_filename}: {subdir}")

        doc = fitz.open(pdf_path)

        # 1. 主路径：caption 驱动
        figures = ImageExtractor._extract_by_caption(doc, subdir, pdf_filename)
        if figures:
            print(f"  [caption-driven] 提取到 {len(figures)} 张 figure")
            doc.close()
            return figures

        # 2. 兜底：embedded-image
        print("  [caption-driven] 未找到 figure caption，回退到 embedded-image 提取")
        figures = ImageExtractor._extract_by_embedded_images(doc, subdir, pdf_filename)
        doc.close()
        print(f"  [embedded-image] 提取到 {len(figures)} 张图")
        return figures

    # ------------------------------------------------------------------
    # 主路径：caption 驱动抠图
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_by_caption(doc, subdir: str, pdf_filename: str) -> List[Dict]:
        """对每页搜 figure caption，每条 caption 上方同栏区域 = figure 区域，整块渲染。"""
        figures_info = []

        for page_num in range(len(doc)):
            page = doc[page_num]
            page_width = page.rect.width
            page_height = page.rect.height

            captions = ImageExtractor._find_captions(page)
            if not captions:
                continue

            columns = ImageExtractor._detect_columns(page)

            # 给每条 caption 标 column_idx (-1 = 全宽 figure)
            for cap in captions:
                cap_rect = cap["rect"]
                if cap_rect.width > page_width * FULL_WIDTH_CAPTION_RATIO:
                    cap["column_idx"] = -1
                else:
                    cap_xc = (cap_rect.x0 + cap_rect.x1) / 2
                    cap["column_idx"] = next(
                        (i for i, (x0, x1) in enumerate(columns) if x0 <= cap_xc <= x1),
                        -1,
                    )

            # 按 column 分组，列内按 Y 排序
            column_caps: Dict[int, List[Dict]] = {}
            for cap in captions:
                column_caps.setdefault(cap["column_idx"], []).append(cap)

            for ci, caps in column_caps.items():
                caps.sort(key=lambda c: c["rect"].y0)

                if ci == -1:
                    col_x0, col_x1 = 0, page_width
                else:
                    col_x0, col_x1 = columns[ci]

                prev_y_bottom = PAGE_TOP_MARGIN
                for cap in caps:
                    cap_rect = cap["rect"]
                    fig_top = prev_y_bottom + 2
                    fig_bottom = cap_rect.y0 - CAPTION_FIGURE_GAP_TOP

                    if fig_bottom - fig_top < MIN_FIGURE_HEIGHT:
                        # 上一条 caption 紧挨着，没有空间留给 figure
                        # 可能是文字密集页（参考文献页），跳过
                        prev_y_bottom = cap_rect.y1
                        continue

                    fig_rect = fitz.Rect(col_x0, fig_top, col_x1, fig_bottom)
                    img_filename = f"p{page_num + 1}_fig{cap['fig_number']}.png"
                    img_path = os.path.join(subdir, img_filename)

                    # 同一 fig_number 跨页/重复时附加列后缀
                    if os.path.exists(img_path):
                        img_filename = f"p{page_num + 1}_fig{cap['fig_number']}_c{ci}.png"
                        img_path = os.path.join(subdir, img_filename)

                    try:
                        pixmap = page.get_pixmap(clip=fig_rect, matrix=fitz.Matrix(2.0, 2.0))
                        pixmap.save(img_path)
                        if not os.path.exists(img_path):
                            prev_y_bottom = cap_rect.y1
                            continue
                    except Exception as exc:
                        print(f"  渲染失败 (page {page_num+1}, fig {cap['fig_number']}): {exc}")
                        prev_y_bottom = cap_rect.y1
                        continue

                    image_bytes = open(img_path, "rb").read()
                    image_base64 = base64.b64encode(image_bytes).decode("utf-8")

                    # caption 自身就是最相关上下文
                    caption_clip = fitz.Rect(
                        col_x0,
                        cap_rect.y0,
                        col_x1,
                        min(page_height, cap_rect.y0 + 80),
                    )
                    caption_text = page.get_text("text", clip=caption_clip).strip()

                    figures_info.append({
                        "pdf_filename": pdf_filename,
                        "page": page_num + 1,
                        "index": cap["fig_number"],
                        "filename": img_filename,
                        "path": img_path,
                        "base64": image_base64,
                        "extension": "png",
                        "context_text": caption_text,
                        "page_text_snippet": page.get_text()[:500],
                        "width": int(fig_rect.width),
                        "height": int(fig_rect.height),
                        "fig_number": cap["fig_number"],
                        "caption_text": caption_text,
                        "extraction_method": "caption",
                    })

                    prev_y_bottom = cap_rect.y1

        return figures_info

    @staticmethod
    def _find_captions(page) -> List[Dict]:
        """
        在页面文本块中找 figure caption。
        条件：block 文本 strip 后以 "Fig. N" 或 "Figure N" 起始。
        """
        captions = []
        blocks = page.get_text("blocks")
        for block in blocks:
            if len(block) < 7:
                continue
            x0, y0, x1, y1, text, _block_no, block_type = block[:7]
            if block_type != 0:  # 只看文本块
                continue
            text = (text or "").strip()
            if not text:
                continue
            # "Fig. 3." / "Figure 3." / "Fig 3 " — 数字后跟非字母字符
            m = re.match(r'^(?:Fig\.?|Figure)\s+(\d+)\b', text)
            if not m:
                continue
            captions.append({
                "rect": fitz.Rect(x0, y0, x1, y1),
                "fig_number": int(m.group(1)),
                "text": text[:200],
            })
        return captions

    @staticmethod
    def _detect_columns(page) -> List[Tuple[float, float]]:
        """
        检测页面栏布局。
        启发式：把所有文本块的 x_start 按 page_mid 划分；左/右各有 ≥3 块时判定为双栏。
        """
        page_width = page.rect.width
        blocks = page.get_text("blocks")
        if not blocks:
            return [(0, page_width)]

        page_mid = page_width / 2
        x_starts = [b[0] for b in blocks if len(b) >= 7 and b[6] == 0]
        if not x_starts:
            return [(0, page_width)]

        left_xs = [x for x in x_starts if x < page_mid]
        right_xs = [x for x in x_starts if x >= page_mid]

        if len(left_xs) >= 3 and len(right_xs) >= 3:
            left_x0 = max(0, min(left_xs) - 5)
            right_x0 = min(right_xs) - 5
            return [
                (left_x0, max(left_x0 + 50, right_x0 - 5)),
                (right_x0, page_width),
            ]

        return [(0, page_width)]

    # ------------------------------------------------------------------
    # 兜底：embedded-image 提取
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_by_embedded_images(doc, subdir: str, pdf_filename: str) -> List[Dict]:
        """扫描每页的嵌入位图，过滤后渲染。仅在 caption 驱动失败时启用。"""
        images_info = []

        for page_num in range(len(doc)):
            page = doc[page_num]
            image_list = page.get_images()

            image_rects = []
            for img in image_list:
                xref = img[0]
                rects = page.get_image_rects(xref)
                if not rects:
                    continue
                rect = rects[0]
                if rect.width < MIN_IMAGE_WIDTH or rect.height < MIN_IMAGE_HEIGHT:
                    continue
                if rect.width * rect.height < MIN_IMAGE_AREA:
                    continue
                image_rects.append(rect)

            if not image_rects:
                continue

            merged_rects = ImageExtractor._merge_nearby_rects(image_rects, MERGE_DISTANCE_THRESHOLD)

            for group_index, merged_rect in enumerate(merged_rects):
                padding = 10
                clip_rect = fitz.Rect(
                    max(0, merged_rect.x0 - padding),
                    max(0, merged_rect.y0 - padding),
                    min(page.rect.width, merged_rect.x1 + padding),
                    min(page.rect.height, merged_rect.y1 + padding),
                )

                mat = fitz.Matrix(2.0, 2.0)
                pixmap = page.get_pixmap(clip=clip_rect, matrix=mat)

                img_filename = f"p{page_num + 1}_fig{group_index + 1}.png"
                img_path = os.path.join(subdir, img_filename)

                try:
                    pixmap.save(img_path)
                    if not os.path.exists(img_path):
                        print(f"Image save failed: {img_path}")
                        continue
                except Exception as exc:
                    print(f"Failed to save image {img_path}: {exc}")
                    continue

                image_bytes = open(img_path, "rb").read()
                image_base64 = base64.b64encode(image_bytes).decode("utf-8")

                page_text = page.get_text()
                context_rect = fitz.Rect(
                    max(0, merged_rect.x0 - 50),
                    max(0, merged_rect.y0 - 30),
                    min(page.rect.width, merged_rect.x1 + 50),
                    min(page.rect.height, merged_rect.y1 + 30),
                )
                context_text = page.get_text("text", clip=context_rect)

                images_info.append({
                    "pdf_filename": pdf_filename,
                    "page": page_num + 1,
                    "index": group_index,
                    "filename": img_filename,
                    "path": img_path,
                    "base64": image_base64,
                    "extension": "png",
                    "context_text": context_text,
                    "page_text_snippet": page_text[:500],
                    "width": int(merged_rect.width),
                    "height": int(merged_rect.height),
                    "extraction_method": "embedded",
                })

        return images_info

    # ------------------------------------------------------------------
    # 通用辅助
    # ------------------------------------------------------------------

    @staticmethod
    def _merge_nearby_rects(rects: List[fitz.Rect], threshold: float) -> List[fitz.Rect]:
        """合并相邻矩形（用于 embedded-image 兜底）"""
        if not rects:
            return []

        sorted_rects = sorted(rects, key=lambda r: (r.y0, r.x0))
        groups = [[sorted_rects[0]]]
        for rect in sorted_rects[1:]:
            attached = False
            for g in groups:
                for gr in g:
                    if ImageExtractor._rect_distance(rect, gr) < threshold:
                        g.append(rect)
                        attached = True
                        break
                if attached:
                    break
            if not attached:
                groups.append([rect])

        merged = []
        for g in groups:
            u = g[0]
            for r in g[1:]:
                u = u | r
            merged.append(u)
        return merged

    @staticmethod
    def _rect_distance(r1: fitz.Rect, r2: fitz.Rect) -> float:
        if r1.x1 < r2.x0:
            dx = r2.x0 - r1.x1
        elif r2.x1 < r1.x0:
            dx = r1.x0 - r2.x1
        else:
            dx = 0
        if r1.y1 < r2.y0:
            dy = r2.y0 - r1.y1
        elif r2.y1 < r1.y0:
            dy = r1.y0 - r2.y1
        else:
            dy = 0
        return (dx ** 2 + dy ** 2) ** 0.5

    # ------------------------------------------------------------------
    # 评分辅助 (供其它模块使用)
    # ------------------------------------------------------------------

    @staticmethod
    def find_metasurface_images(images_info: List[Dict], keywords: List[str] = None) -> List[Dict]:
        """Rank images that are likely to contain metasurface unit-cell structures."""
        if keywords is None:
            keywords = [
                "unit cell",
                "periodic",
                "periodic structure",
                "structural representation",
                "structure",
                "geometrical parameter",
                "size",
                "w",
                "h",
                "d",
                "t",
                "p",
            ]

        candidate_images = []
        for img_info in images_info:
            score = 0
            context_text = (
                img_info.get("context_text", "").lower()
                + img_info.get("page_text_snippet", "").lower()
            )

            for keyword in keywords:
                if keyword.lower() in context_text:
                    score += 5

            dimension_keywords = ["mm", "μm", "nm", "geometrical", "element", "parameters", "parameter"]
            for dim_keyword in dimension_keywords:
                if dim_keyword.lower() in context_text:
                    score += 2

            if score > 0:
                img_info["metasurface_score"] = score
                candidate_images.append(img_info)

        candidate_images.sort(key=lambda item: item.get("metasurface_score", 0), reverse=True)
        return candidate_images

    @staticmethod
    def save_top_metasurface_images(images_info: List[Dict], output_dir: str, top_k: int = 1):
        """Copy the top-ranked metasurface images into the target output directory."""
        scored_images = [img for img in images_info if img.get("metasurface_score", 0) > 0]
        scored_images.sort(key=lambda item: item.get("metasurface_score", 0), reverse=True)

        top_images = scored_images[:top_k]
        os.makedirs(output_dir, exist_ok=True)

        copied_paths = []
        for img in top_images:
            src_path = img["path"]
            filename = os.path.basename(src_path)
            dst_path = os.path.join(output_dir, filename)
            shutil.copy2(src_path, dst_path)
            copied_paths.append(dst_path)
            print(f"Saved top-scoring image: {filename} (score={img['metasurface_score']})")

        return top_images, copied_paths
