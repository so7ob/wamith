import os
import re
import json
import base64
import tempfile
import subprocess
import pymupdf
import gradio as gr
from pathlib import Path
from PIL import Image
from waraqa import Waraqa

from web.config import MODEL_DIR, PYTHON, FONTS_DIR
_local = MODEL_DIR / "models/v1.onnx"
ocr_model = (Waraqa(_local, lines=MODEL_DIR / "book/lines.onnx")
             if _local.is_file() else Waraqa.from_hub("v1"))
_command = [PYTHON, "-m", "waraqa.cli"]
if _local.is_file():
    _command.extend(["--model-dir", str(MODEL_DIR)])

# ألوان هادئة وأنيقة مطابقة لتنسيق كتب التراث والمطبوعات
CATEGORY_COLORS = {
    "title": "#B45309",  # بني ذهبي دافئ للعناوين
    "heading": "#B45309",
    "section_header": "#B45309",
    "header": "#7C3AED",  # بنفسجي هادئ للترويسة
    "running_header": "#7C3AED",
    "footer": "#9333EA",  # للتذييل
    "text": "#0F766E",  # أخضر زمردي هادئ للمتن الأساسي
    "matn": "#0F766E",
    "sharh": "#0369A1",  # أزرق هادئ للشرح
    "footnote": "#991B1B",  # عنابي هادئ للحواشي والهوامش السفلية
    "marginalia": "#6D28D9",  # للحواشي الجانبية
    "poetry": "#15803D",  # أخضر للشعر
    "table": "#BE185D",  # للجدول
    "default": "#0F766E",
}

CATEGORY_NAMES_AR = {
    "title": "عنوان",
    "heading": "عنوان",
    "section_header": "عنوان",
    "header": "ترويسة",
    "running_header": "ترويسة",
    "footer": "تذييل",
    "text": "متن",
    "matn": "متن",
    "sharh": "شرح",
    "footnote": "حاشية",
    "marginalia": "هامش",
    "poetry": "شعر",
    "table": "جدول",
}


def normalize_ar_text(s):
    if not s:
        return ""
    s = re.sub(r"[\u064B-\u065F\u0670]", "", s)  # إزالة التشكيل للمقارنة
    s = re.sub(r"[إأآا]", "ا", s)
    s = re.sub(r"ى", "ي", s)
    s = re.sub(r"ة", "ه", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_from_book_jsonl_line(page_obj):
    """استخراج السطور بدقة مع تصنيفها البنيوي المباشر (title, matn, sharh, footnotes, header, footer, marginalia)"""
    results = []
    if not isinstance(page_obj, dict):
        return results

    # 1. البحث عن القوائم المهيكلة في مخرجات Waraqa JSONL
    structural_keys = [
        "lines",
        "blocks",
        "elements",
        "regions",
        "items",
        "title",
        "titles",
        "headings",
        "header",
        "headers",
        "footer",
        "footers",
        "matn",
        "sharh",
        "footnotes",
        "marginalia",
        "poetry",
        "text",
    ]

    def parse_node(node, role="text"):
        if isinstance(node, dict):
            node_role = str(
                node.get("label")
                or node.get("type")
                or node.get("part")
                or node.get("role")
                or node.get("kind")
                or role
            ).lower()
            txt = node.get("text") or node.get("content") or node.get("line") or node.get("value") or ""
            if not isinstance(txt, str):
                txt = ""

            bbox = None
            if all(k in node for k in ("x0", "y0", "x1", "y1")):
                bbox = [node["x0"], node["y0"], node["x1"], node["y1"]]
            elif all(k in node for k in ("x1", "y1", "x2", "y2")):
                bbox = [node["x1"], node["y1"], node["x2"], node["y2"]]
            elif all(k in node for k in ("left", "top", "width", "height")):
                bbox = [node["left"], node["top"], node["left"] + node["width"], node["top"] + node["height"]]
            elif all(k in node for k in ("x", "y", "w", "h")):
                bbox = [node["x"], node["y"], node["x"] + node["w"], node["y"] + node["h"]]
            else:
                for bkey in ("bbox", "box", "rect", "bounds", "polygon", "quad"):
                    if bkey in node and isinstance(node[bkey], (list, tuple)):
                        val = node[bkey]
                        if len(val) == 4 and all(isinstance(n, (int, float)) for n in val):
                            bbox = list(val)
                            break
                        elif len(val) >= 4 and isinstance(val[0], (list, tuple)):
                            xs = [p[0] for p in val]
                            ys = [p[1] for p in val]
                            bbox = [min(xs), min(ys), max(xs), max(ys)]
                            break

            # إذا كان هناك سطور فرعية داخل الكتلة، نستخرج السطور الفردية للحفاظ على دقة المزامنة سطراً بسطر
            sub_lines = node.get("lines")
            if isinstance(sub_lines, list) and len(sub_lines) > 0:
                for sl in sub_lines:
                    parse_node(sl, node_role)
                return

            if bbox is not None:
                results.append({"bbox": bbox, "text": txt.strip(), "label": node_role})
                return

            for k, v in node.items():
                next_role = k.lower() if k.lower() in CATEGORY_COLORS else node_role
                parse_node(v, next_role)

        elif isinstance(node, list):
            for el in node:
                parse_node(el, role)

    parse_node(page_obj, "text")
    return results


def get_page_lines_data(img_path, jsonl_path=None, page_idx=0, fallback_pdf_path=None, pdf_page_num=0):
    img = Image.open(img_path)
    w, h = img.size
    lines_data = []

    # 1. الأولوية لملف JSONL الذي يحمل تصنيف البنية (عنوان، متن، حاشية، ترويسة)
    if jsonl_path and os.path.exists(jsonl_path):
        with open(jsonl_path, "r", encoding="utf-8") as f:
            raw_lines = [json.loads(line) for line in f if line.strip()]
        if page_idx < len(raw_lines):
            lines_data = extract_from_book_jsonl_line(raw_lines[page_idx])

    # 2. إذا لم يكن في JSONL إحداثيات سطور، نأخذ السطور (lines) وليس الكتل (blocks) من ملف الـ PDF القابل للبحث
    if not lines_data and fallback_pdf_path and os.path.exists(fallback_pdf_path):
        try:
            doc = pymupdf.open(fallback_pdf_path)
            if pdf_page_num < len(doc):
                p = doc[pdf_page_num]
                pw, ph = p.rect.width, p.rect.height
                sx, sy = w / pw, h / ph
                page_dict = p.get_text("dict")
                for b in page_dict.get("blocks", []):
                    if b.get("type") == 0:
                        for l in b.get("lines", []):
                            line_txt = "".join(sp.get("text", "") for sp in l.get("spans", [])).strip()
                            if line_txt:
                                bx = l["bbox"]
                                lines_data.append(
                                    {
                                        "bbox": [bx[0] * sx, bx[1] * sy, bx[2] * sx, bx[3] * sy],
                                        "text": line_txt,
                                        "label": "text",
                                    }
                                )
        except Exception:
            pass

    # 3. الاستدعاء المباشر لكاشف السطور الداخلي لمكتبة Waraqa
    if not lines_data:
        try:
            from waraqa.book import convert

            tmp_out = tempfile.mkdtemp(prefix="waraqa_direct_")
            res = convert(img_path, tmp_out)
            if hasattr(res, "pages") and res.pages:
                page = res.pages[0]
                if hasattr(page, "__dict__"):
                    lines_data = extract_from_book_jsonl_line(page.__dict__)
        except Exception:
            pass

    # تطبيع الإحداثيات وتصنيف المناطق الهندسية تلقائياً إذا كانت مصنفة كـ text عام
    normalized_lines = []
    for idx, item in enumerate(lines_data):
        x1, y1, x2, y2 = item["bbox"]
        if max(x1, y1, x2, y2) <= 1.5:
            x1, y1, x2, y2 = x1 * w, y1 * h, x2 * w, y2 * h
        if x2 > x1 and y2 > y1:
            lbl = item["label"]
            txt = item["text"]
            # تحسين التصنيف البصري الذكي بناءً على الموقع الهندسي ومحتوى السطر
            if lbl in ("text", "default", "line"):
                rel_y = y1 / h
                box_w_ratio = (x2 - x1) / w
                if rel_y < 0.08 and box_w_ratio < 0.45:
                    lbl = "header"
                elif rel_y > 0.86 and (re.match(r"^[\(\[﴿]?\s*[٠-٩0-9]+\s*[\)\]﴾]?", txt) or "باب رقم" in txt):
                    lbl = "footnote"
                elif rel_y < 0.22 and box_w_ratio < 0.55 and len(txt) < 45:
                    lbl = "title"

            normalized_lines.append(
                {"id": idx, "bbox": [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)], "text": txt, "label": lbl}
            )

    return normalized_lines, w, h


def split_text_by_pages(full_text, num_expected_pages):
    if not full_text or not full_text.strip():
        return [{"printed": "", "text": ""}] * max(1, num_expected_pages)

    pattern = r"<<<WARAQA_PAGE_(\d+)(?:\|(.*?))?>>>"
    parts = re.split(pattern, full_text)
    if len(parts) > 1:
        pages_dict = {}
        prefix_text = parts[0].strip()
        for i in range(1, len(parts), 3):
            p_num = int(parts[i])
            p_printed = (parts[i + 1] or "").strip()
            p_content = parts[i + 2].strip()
            if i == 1 and prefix_text:
                p_content = (prefix_text + "\n" + p_content).strip()
            pages_dict[p_num] = {"printed": p_printed, "text": p_content}

        if pages_dict:
            return [pages_dict.get(idx, {"printed": "", "text": ""}) for idx in range(1, num_expected_pages + 1)]

    res = [{"printed": "", "text": full_text.strip()}]
    while len(res) < num_expected_pages:
        res.append({"printed": "", "text": ""})
    return res


def align_page_lines_with_text(lines_data, page_text):
    """ربط المربعات بالأسطر النصية عبر التشابه النصي الفعلي لمنع انزياح الترتيب"""
    text_lines = [l.strip() for l in page_text.splitlines() if l.strip()]
    if not lines_data and text_lines:
        return [{"id": i, "bbox": None, "text": t, "label": "text"} for i, t in enumerate(text_lines)]

    # إذا كانت المربعات تحتوي على نصوصها المستخرجة مباشرة (وهو الوضع الدقيق)، نعتمدها ونطابقها بأقرب سطر نصي
    norm_text_lines = [normalize_ar_text(t) for t in text_lines]
    used_text_indices = set()

    for item in lines_data:
        box_txt = (item.get("text") or "").strip()
        if not box_txt:
            continue
        norm_box = normalize_ar_text(box_txt)
        best_idx = -1
        best_score = 0.0

        for idx_l, n_tl in enumerate(norm_text_lines):
            if idx_l in used_text_indices or not n_tl:
                continue
            if norm_box == n_tl:
                best_idx = idx_l
                best_score = 1.0
                break
            # حساب نسبة التداخل بين الكلمات
            w1 = set(norm_box.split())
            w2 = set(n_tl.split())
            if w1 and w2:
                overlap = len(w1 & w2) / max(len(w1), len(w2))
                if overlap > best_score and overlap >= 0.45:
                    best_score = overlap
                    best_idx = idx_l

        if best_idx != -1:
            item["text"] = text_lines[best_idx]
            item["order_key"] = best_idx
            used_text_indices.add(best_idx)
        else:
            # الاحتفاظ بنص المربع الأصلي وترتيبه المكاني (من الأعلى للأسفل)
            item["order_key"] = 10000 + item["bbox"][1]

    # ترتيب العرض في مستعرض النص حسب ترتيب القراءة الصحيح
    lines_data.sort(key=lambda x: x.get("order_key", x["bbox"][1] if x.get("bbox") else 0))

    # إعادة ترقيم المعرفات (id) بحيث يطابق كل مربع سطره 100%
    for new_id, item in enumerate(lines_data):
        item["id"] = new_id

    return lines_data


def build_synchronized_reader_html(
    img_path,
    lines_data,
    w,
    h,
    page_num=1,
    total_pages=1,
    printed_page="",
    show_boxes=True,
    color_by_type=True,
    box_color="#0F766E",
    highlight_color="#D97706",
    opacity=25,
    uid="pdf",
):
    with open(img_path, "rb") as f:
        b64_img = base64.b64encode(f.read()).decode("utf-8")
    ext = Path(img_path).suffix.lstrip(".").lower() or "png"
    if ext == "jpg":
        ext = "jpeg"

    fill_alpha = round(opacity / 255.0, 2)
    svg_rects = []
    text_spans = []

    for item in lines_data:
        lid = item["id"]
        lbl = item["label"]
        raw_txt = item.get("text") or ""
        safe_txt = raw_txt.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

        base_hex = box_color
        role_ar = "متن"
        if color_by_type:
            for k, v in CATEGORY_COLORS.items():
                if k in lbl:
                    base_hex = v
                    role_ar = CATEGORY_NAMES_AR.get(k, "متن")
                    break

        has_box = item.get("bbox") is not None
        if show_boxes and has_box:
            x1, y1, x2, y2 = item["bbox"]
            bw = x2 - x1
            bh = y2 - y1
            # رسم مستطيلات هادئة وأنيقة بحدود دقيقة وتظليل خفيف
            svg_rects.append(
                f'<rect id="box-{uid}-{lid}" class="w-box-{uid}" data-id="{lid}" '
                f'data-base="{base_hex}" data-hl="{highlight_color}" data-alpha="{fill_alpha}" '
                f'x="{x1}" y="{y1}" width="{bw}" height="{bh}" rx="3" '
                f'style="fill:{base_hex}; fill-opacity:{fill_alpha}; stroke:{base_hex}; stroke-width:2; stroke-opacity:0.85; cursor:pointer; transition:all 0.15s ease;">'
                f"<title>[{role_ar}] {safe_txt}</title></rect>"
            )

        if raw_txt:
            badge = (
                f'<span style="display:inline-block; font-size:11px; padding:1px 7px; border-radius:4px; '
                f'background:{base_hex}18; color:{base_hex}; border:1px solid {base_hex}40; margin-left:8px; font-weight:600;">{role_ar}</span>'
                if color_by_type
                else ""
            )
            # تنسيق إضافي للعناوين والحواشي داخل مستعرض النص
            extra_style = ""
            if "title" in lbl or "heading" in lbl:
                extra_style = "font-weight:700; font-size:19px; color:#78350F !important;"
            elif "footnote" in lbl:
                extra_style = "font-size:15px; color:#7F1D1D !important; border-top:1px dashed #fca5a5; margin-top:6px; padding-top:8px;"
            elif "header" in lbl:
                extra_style = "font-size:14px; color:#5B21B6 !important; text-align:center;"

            text_spans.append(
                f'<div id="line-{uid}-{lid}" class="w-line-{uid}" data-id="{lid}" data-hl="{highlight_color}" '
                f'style="padding:7px 12px; margin-bottom:5px; border-radius:6px; cursor:pointer; '
                f"border-right:4px solid transparent; transition:all 0.15s ease; user-select:text; "
                f'color:#1e293b !important; background-color:#ffffff; {extra_style}">'
                f'{badge}<span class="line-content" style="color:inherit !important;">{safe_txt}</span></div>'
            )

    rects_html = "\n".join(svg_rects)
    lines_html = (
        "\n".join(text_spans)
        if text_spans
        else '<div style="color:#475569 !important; text-align:center; padding:40px;">لا يوجد نص مستخرج في هذه الصفحة</div>'
    )

    printed_badge = (
        f' • ترقيم الكتاب الأصلي: <b style="color:#0f172a !important;">{printed_page}</b>'
        if printed_page and printed_page != "None"
        else ""
    )

    # خلفية هادئة ومريحة للعين في لوحة المعاينة (#F5F3EE ورق عتيق هادئ بدلاً من الأسود الحاد)
    html_layout = f"""
    <div id="sync-root-{uid}" data-uid="{uid}" data-hl="{highlight_color}" style="display:grid; grid-template-columns: 1fr 1fr; gap:14px; width:100%;" dir="rtl">
        <!-- اللوحة اليمنى: مستعرض النص التفاعلي -->
        <div style="display:flex; flex-direction:column; border:1px solid #cbd5e1; border-radius:10px; background:#ffffff !important; overflow:hidden; height:630px; box-shadow: 0 2px 8px rgba(0,0,0,0.05);">
            <div style="background:#f1f5f9 !important; padding:10px 14px; border-bottom:1px solid #cbd5e1; display:flex; justify-content:space-between; align-items:center; font-size:13px; color:#0f172a !important;">
                <span style="color:#0f172a !important;">📝 <b style="color:#0f172a !important;">مستعرض النص التفاعلي</b> (انقر أو ظلّل)</span>
                <span style="color:#0f172a !important;">صفحة <b style="color:#0f172a !important;">{page_num}</b> من <b style="color:#0f172a !important;">{total_pages}</b>{printed_badge}</span>
            </div>
            <div id="reader-pane-{uid}" data-uid="{uid}" data-hl="{highlight_color}"
                 contenteditable="true" spellcheck="false"
                 style="flex:1; padding:16px 18px; overflow-y:auto; font-size:17px; line-height:2.0; color:#1e293b !important; outline:none; background:#fffef9 !important;">
                {lines_html}
            </div>
            <div style="background:#f8fafc !important; padding:7px 14px; border-top:1px solid #e2e8f0; font-size:12px; color:#475569 !important; display:flex; justify-content:space-between;">
                <span style="color:#475569 !important;">الأسطر المكتشفة: <b>{len(lines_data)}</b></span>
                <span style="color:#475569 !important;">انقر على أي سطر أو مربعه للمزامنة الفورية</span>
            </div>
        </div>

        <!-- اللوحة اليسرى: معاينة الصفحة بخلفية هادئة ومريحة -->
        <div style="display:flex; flex-direction:column; border:1px solid #cbd5e1; border-radius:10px; background:#F3F1EC !important; overflow:hidden; height:630px; box-shadow: 0 2px 8px rgba(0,0,0,0.05);">
            <div style="background:#E7E4DC !important; padding:10px 14px; border-bottom:1px solid #d6d3cb; display:flex; justify-content:space-between; align-items:center; font-size:13px; color:#1e293b !important;">
                <span style="color:#1e293b !important;">🖼️ <b style="color:#1e293b !important;">المعاينة البصرية للصفحة</b> (انقر على أي مربع)</span>
                <span style="color:#1e293b !important;">صفحة <b style="color:#1e293b !important;">{page_num}</b> من <b style="color:#1e293b !important;">{total_pages}</b></span>
            </div>
            <div style="flex:1; overflow:auto; display:flex; justify-content:center; align-items:flex-start; padding:12px; background:#F3F1EC !important;">
                <svg viewBox="0 0 {w} {h}" style="width:100%; height:auto; display:block; border-radius:6px; box-shadow: 0 4px 12px rgba(0,0,0,0.08); background:#ffffff;">
                    <image href="data:image/{ext};base64,{b64_img}" x="0" y="0" width="{w}" height="{h}" />
                    {rects_html}
                </svg>
            </div>
        </div>
    </div>
    """
    return html_layout


def render_pdf_pages_as_images(pdf_path, out_dir, pages_range=None):
    doc = pymupdf.open(pdf_path)
    total_pages = len(doc)
    target_indices = list(range(total_pages))
    if pages_range and pages_range.strip():
        target_indices = []
        for part in pages_range.split(","):
            part = part.strip()
            if "-" in part:
                s, e = map(int, part.split("-"))
                target_indices.extend(range(max(0, s - 1), min(total_pages, e)))
            elif part.isdigit():
                idx = int(part) - 1
                if 0 <= idx < total_pages:
                    target_indices.append(idx)

    img_paths = []
    for idx in target_indices:
        page = doc[idx]
        pix = page.get_pixmap(dpi=150)
        p_path = os.path.join(out_dir, f"preview_page_{idx + 1}.png")
        pix.save(p_path)
        img_paths.append((p_path, idx + 1))
    return img_paths


def process_pdf(
    pdf_file,
    pages_range,
    book_title,
    workers,
    page_breaks,
    no_english,
    model_version,
    show_boxes,
    color_by_type,
    box_color,
    highlight_color,
    opacity,
):
    if pdf_file is None:
        return "", None, "يرجى رفع ملف PDF أولاً.", gr.update(minimum=1, maximum=2, value=1, visible=False), {}, ""

    out_dir = tempfile.mkdtemp(prefix="waraqa_out_")
    pdf_path = pdf_file.name

    cmd = [
        *_command,
        pdf_path,
        "-o",
        out_dir,
        "--workers",
        str(int(workers)),
        "--version",
        model_version,
        "--page-separator",
        "<<<WARAQA_PAGE_{page}|{printed_page}>>>",
    ]
    if pages_range and pages_range.strip():
        cmd.extend(["--pages", pages_range.strip()])
    if book_title and book_title.strip():
        cmd.extend(["--title", book_title.strip()])
    if page_breaks:
        cmd.append("--page-breaks")
    if no_english:
        cmd.append("--no-english")

    try:
        subprocess.run(cmd, check=True)
        output_files = [str(p) for p in Path(out_dir).rglob("*") if p.is_file()]

        raw_txt = ""
        jsonl_path = None
        searchable_pdf = None
        for f in output_files:
            if f.endswith(".txt"):
                with open(f, "r", encoding="utf-8") as file_obj:
                    raw_txt = file_obj.read()
            elif f.endswith(".jsonl"):
                jsonl_path = f
            elif f.endswith(".pdf"):
                searchable_pdf = f

        page_items = render_pdf_pages_as_images(pdf_path, out_dir, pages_range)
        num_pages = len(page_items)
        split_pages = split_text_by_pages(raw_txt, num_pages)

        pages_cache = []
        total_words = 0
        for idx, (img_p, real_page_num) in enumerate(page_items):
            p_info = split_pages[idx] if idx < len(split_pages) else {"printed": "", "text": ""}
            p_text = p_info["text"]
            total_words += len(p_text.split())

            l_data, w, h = get_page_lines_data(img_p, jsonl_path, idx, searchable_pdf, idx)
            l_data = align_page_lines_with_text(l_data, p_text)

            pages_cache.append(
                {
                    "img_path": img_p,
                    "lines": l_data,
                    "w": w,
                    "h": h,
                    "page_num": real_page_num,
                    "printed": p_info["printed"],
                }
            )

        first_html = ""
        if pages_cache:
            p0 = pages_cache[0]
            first_html = build_synchronized_reader_html(
                p0["img_path"],
                p0["lines"],
                p0["w"],
                p0["h"],
                1,
                num_pages,
                p0["printed"],
                show_boxes,
                color_by_type,
                box_color,
                highlight_color,
                opacity,
                "pdf",
            )

        state_data = {"pages": pages_cache}
        max_p = max(2, num_pages)
        stats = f"📚 **تمت المعالجة بنجاح:** {num_pages} صفحة | 📝 **إجمالي الكلمات:** {total_words} كلمة"

        clean_full_text = re.sub(r"<<<WARAQA_PAGE_(\d+)(?:\|(.*?))?>>>", r"\n--- صفحة \1 ---\n", raw_txt).strip()

        return (
            first_html,
            output_files,
            stats,
            gr.update(minimum=1, maximum=max_p, value=1, visible=(num_pages > 1)),
            state_data,
            clean_full_text,
        )
    except Exception as e:
        return (
            f"<div style='color:red; padding:20px;'>حدث خطأ أثناء المعالجة: {str(e)}</div>",
            None,
            "❌ فشلت المعالجة",
            gr.update(visible=False),
            {},
            "",
        )


def update_pdf_preview(state_data, page_num, show_boxes, color_by_type, box_color, highlight_color, opacity):
    if not state_data or not state_data.get("pages"):
        return ""
    idx = int(page_num) - 1
    pages = state_data["pages"]
    if 0 <= idx < len(pages):
        p = pages[idx]
        return build_synchronized_reader_html(
            p["img_path"],
            p["lines"],
            p["w"],
            p["h"],
            idx + 1,
            len(pages),
            p["printed"],
            show_boxes,
            color_by_type,
            box_color,
            highlight_color,
            opacity,
            "pdf",
        )
    return ""


def change_page(state_data, current_page, delta, show_boxes, color_by_type, box_color, highlight_color, opacity):
    if not state_data or not state_data.get("pages"):
        return current_page, ""
    total = len(state_data["pages"])
    new_page = max(1, min(total, int(current_page) + delta))
    html = update_pdf_preview(state_data, new_page, show_boxes, color_by_type, box_color, highlight_color, opacity)
    return new_page, html


def process_image(
    image_path,
    is_full_page,
    no_crop,
    no_split,
    no_english,
    show_boxes,
    color_by_type,
    box_color,
    highlight_color,
    opacity,
):
    if image_path is None:
        return "", None, "يرجى رفع صورة أولاً.", {}

    if is_full_page:
        out_dir = tempfile.mkdtemp(prefix="waraqa_img_")
        cmd = [
            *_command,
            image_path,
            "--page",
            "-o",
            out_dir,
            "--page-separator",
            "<<<WARAQA_PAGE_{page}|{printed_page}>>>",
        ]
        if no_english:
            cmd.append("--no-english")

        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        if res.returncode != 0:
            return f"<div style='color:red;'>خطأ أثناء المعالجة: {res.stderr}</div>", None, "❌ خطأ", {}

        output_files = [str(p) for p in Path(out_dir).rglob("*") if p.is_file()]
        raw_txt = ""
        jsonl_path = None
        searchable_pdf = None

        for f in output_files:
            if f.endswith(".txt"):
                with open(f, "r", encoding="utf-8") as file_obj:
                    raw_txt = file_obj.read()
            elif f.endswith(".jsonl"):
                jsonl_path = f
            elif f.endswith(".pdf"):
                searchable_pdf = f

        split_pages = split_text_by_pages(raw_txt, 1)
        p_info = split_pages[0]

        l_data, w, h = get_page_lines_data(image_path, jsonl_path, 0, searchable_pdf, 0)
        l_data = align_page_lines_with_text(l_data, p_info["text"])

        html = build_synchronized_reader_html(
            image_path,
            l_data,
            w,
            h,
            1,
            1,
            p_info["printed"],
            show_boxes,
            color_by_type,
            box_color,
            highlight_color,
            opacity,
            "img",
        )
        state_data = {"img_path": image_path, "lines": l_data, "w": w, "h": h, "printed": p_info["printed"]}
        return html, output_files, f"✅ تم تحليل الصورة وربط **{len(l_data)}** سطراً تفاعلياً.", state_data
    else:
        cmd = [*_command, image_path]
        if no_crop:
            cmd.append("--no-crop")
        if no_split:
            cmd.append("--no-split")
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        text = res.stdout.strip() if res.returncode == 0 else ocr_model.read(image_path)

        im = Image.open(image_path)
        w, h = im.size
        l_data = [{"id": 0, "bbox": [0, 0, w, h], "text": text, "label": "text"}]
        html = build_synchronized_reader_html(
            image_path, l_data, w, h, 1, 1, "", show_boxes, color_by_type, box_color, highlight_color, opacity, "img"
        )
        return (
            html,
            None,
            "✅ تمت قراءة السطر النصي بنجاح.",
            {"img_path": image_path, "lines": l_data, "w": w, "h": h, "printed": ""},
        )


def update_img_preview(state_data, show_boxes, color_by_type, box_color, highlight_color, opacity):
    if not state_data or not state_data.get("img_path"):
        return ""
    return build_synchronized_reader_html(
        state_data["img_path"],
        state_data["lines"],
        state_data["w"],
        state_data["h"],
        1,
        1,
        state_data.get("printed", ""),
        show_boxes,
        color_by_type,
        box_color,
        highlight_color,
        opacity,
        "img",
    )


global_sync_js = """
function initGlobalDelegation() {
    if (window._waraqaDelegationReady) return;
    window._waraqaDelegationReady = true;

    function clearAll(uid) {
        document.querySelectorAll('.w-box-' + uid).forEach(function(b) {
            var base = b.getAttribute('data-base') || '#0F766E';
            var alpha = b.getAttribute('data-alpha') || '0.12';
            b.style.fill = base;
            b.style.fillOpacity = alpha;
            b.style.stroke = base;
            b.style.strokeWidth = '2';
        });
        document.querySelectorAll('.w-line-' + uid).forEach(function(l) {
            l.style.backgroundColor = '#ffffff';
            l.style.borderRightColor = 'transparent';
            l.style.boxShadow = 'none';
        });
    }

    function highlightPair(uid, id, hlColor, scrollSource) {
        clearAll(uid);
        var box = document.getElementById('box-' + uid + '-' + id);
        var line = document.getElementById('line-' + uid + '-' + id);

        if (box) {
            box.style.fill = hlColor;
            box.style.fillOpacity = '0.35';
            box.style.stroke = hlColor;
            box.style.strokeWidth = '3.5';
            if (scrollSource === 'text') {
                box.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
        }
        if (line) {
            line.style.backgroundColor = '#FEF3C7';
            line.style.borderRightColor = hlColor;
            line.style.boxShadow = '0 2px 6px rgba(0,0,0,0.06)';
            if (scrollSource === 'box') {
                line.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
        }
    }

    document.addEventListener('click', function(e) {
        var box = e.target.closest('rect[id^="box-"]');
        if (box) {
            var parts = box.id.split('-');
            var uid = parts[1];
            var id = parts[2];
            var hlColor = box.getAttribute('data-hl') || '#D97706';
            highlightPair(uid, id, hlColor, 'box');
            return;
        }

        var line = e.target.closest('div[id^="line-"]');
        if (line) {
            var sel = window.getSelection();
            if (sel && !sel.isCollapsed && sel.toString().trim().length > 0) {
                return;
            }
            var parts = line.id.split('-');
            var uid = parts[1];
            var id = parts[2];
            var hlColor = line.getAttribute('data-hl') || '#D97706';
            highlightPair(uid, id, hlColor, 'text');
        }
    }, true);

    function checkTextSelection() {
        var sel = window.getSelection();
        if (!sel || sel.isCollapsed || sel.toString().trim().length === 0) return;

        ['pdf', 'img'].forEach(function(uid) {
            var pane = document.getElementById('reader-pane-' + uid);
            if (!pane) return;
            var hlColor = pane.getAttribute('data-hl') || '#D97706';
            var matchedIds = [];

            pane.querySelectorAll('div[id^="line-"]').forEach(function(line) {
                if (sel.containsNode(line, true)) {
                    matchedIds.push(line.getAttribute('data-id'));
                }
            });

            if (matchedIds.length > 0) {
                clearAll(uid);
                matchedIds.forEach(function(id, idx) {
                    var box = document.getElementById('box-' + uid + '-' + id);
                    var line = document.getElementById('line-' + uid + '-' + id);
                    if (box) {
                        box.style.fill = hlColor;
                        box.style.fillOpacity = '0.35';
                        box.style.stroke = hlColor;
                        box.style.strokeWidth = '3.5';
                        if (idx === 0) {
                            box.scrollIntoView({ behavior: 'smooth', block: 'center' });
                        }
                    }
                    if (line) {
                        line.style.backgroundColor = '#FEF3C7';
                        line.style.borderRightColor = hlColor;
                    }
                });
            }
        });
    }

    document.addEventListener('mouseup', checkTextSelection, true);
    document.addEventListener('keyup', checkTextSelection, true);
}
"""

custom_css = """

* { font-family: 'Cairo', sans-serif !important; }
.header-banner { background: linear-gradient(135deg, #1e293b 0%, #0f766e 100%); padding: 18px 24px; border-radius: 12px; color: white; margin-bottom: 14px; text-align: right; }
.header-banner h1 { color: white !important; margin: 0 0 4px 0 !important; font-size: 23px !important; }
.header-banner p { color: #e2e8f0 !important; margin: 0 !important; font-size: 14px !important; }
.legend-bar { display: flex; flex-wrap: wrap; gap: 16px; justify-content: flex-end; padding: 9px 14px; background: #F8F7F4; border-radius: 8px; border: 1px solid #E2DFD7; font-size: 13px; color: #1e293b; margin-bottom: 10px; }
"""

with gr.Blocks(title="استوديو ورقة التفاعلي - Waraqa Studio") as demo:
    gr.HTML("""
    <div class="header-banner" dir="rtl">
        <h1>📖 استوديو ورقة التفاعلي (Waraqa OCR Studio)</h1>
        <p>مستعرض ثنائي متزامن بالصفحات والترقيم — يميز الترويسة والعناوين والمتن والحواشي بألوان هادئة ومريحة</p>
    </div>
    """)

    with gr.Tabs():
        # ================= التبويب الأول: PDF =================
        with gr.Tab("📚 معالجة الكتب وملفات PDF"):
            pdf_state = gr.State({})
            with gr.Row():
                with gr.Column(scale=1, min_width=300):
                    with gr.Group():
                        pdf_input = gr.File(label="1. اختر ملف الكتاب (PDF)", file_types=[".pdf"])
                        book_title_input = gr.Textbox(
                            label="عنوان الكتاب في EPUB/DOCX (اختياري)", placeholder="مثال: مفتاح التجويد"
                        )
                        pages_input = gr.Textbox(label="نطاق الصفحات (--pages)", placeholder="مثال: 1-10, 15")
                        with gr.Row():
                            workers_input = gr.Slider(minimum=1, maximum=16, value=4, step=1, label="أنوية المعالج")
                            version_input = gr.Dropdown(["v1", "v1-int8"], value="v1", label="إصدار النموذج")
                        with gr.Row():
                            breaks_input = gr.Checkbox(value=True, label="فواصل الصفحات (--page-breaks)")
                            no_eng_pdf = gr.Checkbox(value=False, label="تعطيل الإنجليزية (--no-english)")

                    with gr.Accordion("🎨 إعدادات التحديد والتظليل المتزامن", open=True):
                        pdf_show_boxes = gr.Checkbox(value=True, label="إظهار مربعات التحديد البصري")
                        pdf_color_by_type = gr.Checkbox(value=True, label="تلوين تلقائي (ترويسة، عنوان، متن، حاشية)")
                        with gr.Row():
                            pdf_box_color = gr.ColorPicker(value="#0F766E", label="لون المربعات")
                            pdf_hl_color = gr.ColorPicker(value="#D97706", label="لون التمييز النشط")
                        pdf_opacity = gr.Slider(minimum=10, maximum=100, value=25, step=5, label="شفافية التظليل")

                    pdf_btn = gr.Button("🚀 بدء استخراج النص والتحليل", variant="primary", size="lg")

                with gr.Column(scale=3):
                    pdf_stats_md = gr.Markdown("")
                    gr.HTML("""
                    <div class="legend-bar" dir="rtl">
                        <span><b>دليل الألوان البنيوية:</b></span>
                        <span style="color:#7C3AED;">■ ترويسة / تذييل</span>
                        <span style="color:#B45309;">■ عنوان</span>
                        <span style="color:#0F766E;">■ متن أساسي</span>
                        <span style="color:#0369A1;">■ شرح</span>
                        <span style="color:#991B1B;">■ حاشية / هامش</span>
                        <span style="color:#15803D;">■ شعر</span>
                        <span style="color:#D97706;">■ المحدد حالياً</span>
                    </div>
                    """)

                    pdf_sync_viewer = gr.HTML()

                    with gr.Row():
                        prev_page_btn = gr.Button("⬅️ الصفحة السابقة", size="sm")
                        pdf_page_slider = gr.Slider(
                            minimum=1, maximum=2, value=1, step=1, label="الانتقال السريع بين الصفحات", visible=False
                        )
                        next_page_btn = gr.Button("الصفحة التالية ➡️", size="sm")

                    with gr.Accordion("📄 عرض النص الكامل للكتاب دفعة واحدة + تحميل الملفات", open=False):
                        pdf_full_text_out = gr.Textbox(label="النص الكامل المجمّع", lines=12, rtl=True, buttons=["copy"])
                    pdf_files_out = gr.Files(label="📥 تحميل المخرجات (Word, EPUB, PDF بحث, Markdown, JSONL)")

            pdf_btn.click(
                fn=process_pdf,
                inputs=[
                    pdf_input,
                    pages_input,
                    book_title_input,
                    workers_input,
                    breaks_input,
                    no_eng_pdf,
                    version_input,
                    pdf_show_boxes,
                    pdf_color_by_type,
                    pdf_box_color,
                    pdf_hl_color,
                    pdf_opacity,
                ],
                outputs=[pdf_sync_viewer, pdf_files_out, pdf_stats_md, pdf_page_slider, pdf_state, pdf_full_text_out],
            )

            for trigger in [
                pdf_page_slider,
                pdf_show_boxes,
                pdf_color_by_type,
                pdf_box_color,
                pdf_hl_color,
                pdf_opacity,
            ]:
                trigger.change(
                    fn=update_pdf_preview,
                    inputs=[
                        pdf_state,
                        pdf_page_slider,
                        pdf_show_boxes,
                        pdf_color_by_type,
                        pdf_box_color,
                        pdf_hl_color,
                        pdf_opacity,
                    ],
                    outputs=pdf_sync_viewer,
                )

            prev_page_btn.click(
                fn=lambda st, pg, sb, cbt, bc, hc, op: change_page(st, pg, -1, sb, cbt, bc, hc, op),
                inputs=[
                    pdf_state,
                    pdf_page_slider,
                    pdf_show_boxes,
                    pdf_color_by_type,
                    pdf_box_color,
                    pdf_hl_color,
                    pdf_opacity,
                ],
                outputs=[pdf_page_slider, pdf_sync_viewer],
            )
            next_page_btn.click(
                fn=lambda st, pg, sb, cbt, bc, hc, op: change_page(st, pg, 1, sb, cbt, bc, hc, op),
                inputs=[
                    pdf_state,
                    pdf_page_slider,
                    pdf_show_boxes,
                    pdf_color_by_type,
                    pdf_box_color,
                    pdf_hl_color,
                    pdf_opacity,
                ],
                outputs=[pdf_page_slider, pdf_sync_viewer],
            )

        # ================= التبويب الثاني: الصور =================
        with gr.Tab("🖼️ قراءة الصور والصفحات المصورة"):
            img_state = gr.State({})
            with gr.Row():
                with gr.Column(scale=1, min_width=300):
                    img_input = gr.Image(type="filepath", label="ارفع صورة صفحة أو سطر نصي")
                    full_page_chk = gr.Checkbox(value=True, label="معالجة كصفحة كاملة (--page)")
                    with gr.Row():
                        no_crop_chk = gr.Checkbox(value=False, label="بدون قص الهوامش (--no-crop)")
                        no_split_chk = gr.Checkbox(value=False, label="بدون تقسيم (--no-split)")
                    no_eng_img = gr.Checkbox(value=False, label="تعطيل الإنجليزية (--no-english)")

                    with gr.Accordion("🎨 إعدادات التحديد والتظليل المتزامن", open=True):
                        img_show_boxes = gr.Checkbox(value=True, label="إظهار مربعات التحديد البصري")
                        img_color_by_type = gr.Checkbox(value=True, label="تلوين تلقائي (ترويسة، عنوان، متن، حاشية)")
                        with gr.Row():
                            img_box_color = gr.ColorPicker(value="#0F766E", label="لون المربعات")
                            img_hl_color = gr.ColorPicker(value="#D97706", label="لون التمييز النشط")
                        img_opacity = gr.Slider(minimum=10, maximum=100, value=25, step=5, label="شفافية التظليل")

                    img_btn = gr.Button("🔍 استخراج النص من الصورة", variant="primary", size="lg")

                with gr.Column(scale=3):
                    img_stats_md = gr.Markdown("")
                    img_sync_viewer = gr.HTML()
                    img_files_out = gr.Files(label="📥 تحميل ملفات الصورة الناتجة")

            img_btn.click(
                fn=process_image,
                inputs=[
                    img_input,
                    full_page_chk,
                    no_crop_chk,
                    no_split_chk,
                    no_eng_img,
                    img_show_boxes,
                    img_color_by_type,
                    img_box_color,
                    img_hl_color,
                    img_opacity,
                ],
                outputs=[img_sync_viewer, img_files_out, img_stats_md, img_state],
            )

            for trigger in [img_show_boxes, img_color_by_type, img_box_color, img_hl_color, img_opacity]:
                trigger.change(
                    fn=update_img_preview,
                    inputs=[img_state, img_show_boxes, img_color_by_type, img_box_color, img_hl_color, img_opacity],
                    outputs=img_sync_viewer,
                )

    demo.load(fn=None, js=global_sync_js)

# Use the provisioned font without a network request.
if (FONTS_DIR / "Cairo.ttf").is_file():
    _font = base64.b64encode((FONTS_DIR / "Cairo.ttf").read_bytes()).decode("ascii")
    custom_css = "@font-face{font-family:Cairo;src:url(data:font/ttf;base64," + _font + ")}" + custom_css

if __name__ == "__main__":
    demo.launch(inbrowser=os.getenv("WAMITH_NO_BROWSER") != "1", server_port=int(os.getenv("WAMITH_UI_PORT", "7860")), theme=gr.themes.Soft(primary_hue="teal", neutral_hue="stone"), css=custom_css)
