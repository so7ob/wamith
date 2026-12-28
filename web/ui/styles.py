"""Gradio launch theme and the reader's paper palette."""

import base64

import gradio as gr

from web.config import FONTS_DIR

CSS = """
.v2-header-tools { margin-inline-start:auto; display:flex; gap:14px; align-items:center;
  flex-wrap:wrap; color:#e2f2eb; }
.studio-header h1 small { font-size:13px; color:#f4d99b; }
.v2-header-tools button,.v2-card button,.history-table button {cursor:pointer; border:1px solid #91ad9d;
  background:#f4f8f4; color:#164335; border-radius:8px; padding:7px 12px; font:inherit;}
#studio-tabs > .tab-nav { background:var(--body-background-fill); }
.v2-metrics { display:grid; grid-template-columns:repeat(auto-fit,minmax(135px,1fr)); gap:10px; }
.v2-metrics > div { padding:13px; background:#e7f0e9; border:1px solid #c8dbcc; border-radius:11px;
  display:flex; flex-direction:column; color:#184a38;}
.v2-metrics b {font-size:25px;}.v2-metrics span {font-size:13px;}
.v2-grid {display:grid; grid-template-columns:repeat(auto-fill,minmax(245px,1fr));gap:12px;}
.v2-card {display:flex; align-items:center; padding:12px; gap:13px; border:1px solid #ceddd4;
  border-radius:12px; background:var(--block-background-fill); min-width:0;}
.v2-card img,.v2-cover-empty {width:75px;height:106px;object-fit:contain;background:#e3e9de;border-radius:5px;}
.v2-card h3 {font-size:16px;margin:0;overflow-wrap:anywhere;}.v2-card small {font-size:11px;}
.v2-card p {margin:5px 0;}.v2-bridge {display:none!important;}
.v2-screen:not(.v2-active) {display:none!important;}
#screen-import:not([data-import-level="advanced"]) .v2-advanced,
#screen-import[data-import-level="advanced"] .v2-simple {display:none!important;}
.v2-nav {display:flex;direction:rtl;gap:5px;flex-wrap:wrap;background:#e9f0e9;padding:7px;border-radius:11px;}
.v2-nav button {flex:1 1 auto;padding:11px 12px;min-height:44px;border:1px solid transparent;
  border-radius:8px;color:#244838;background:transparent;cursor:pointer;font:inherit;}
.v2-nav button[aria-current="page"] {background:#245a48;color:white;border-color:#397a64;}
.v2-nav button:focus-visible {outline:2px solid #b88a3c;outline-offset:2px;}
.v2-runtime {display:flex;align-items:center;flex-wrap:wrap;gap:8px 18px;padding:6px 12px;
 border:1px solid #cadcd0;border-radius:9px;background:var(--block-background-fill);font-size:12px;}
.v2-runtime button {padding:5px 11px;border:1px solid #95b2a1;background:#ebf3ed;color:#24533f;border-radius:7px;}
.v2-runtime details {cursor:pointer;}
.task-result {padding:14px; border-radius:12px; background:var(--block-background-fill); color:var(--body-text-color); }
.task-result summary { cursor:pointer; margin-block:10px; font-weight:600; }
.task-result pre { white-space:pre-wrap; overflow-wrap:anywhere; font:inherit; line-height:1.9; }
.task-result button, #v2-task-table button, #api-recent button { margin:3px; white-space:nowrap; }
#v2-task-table td:first-child { min-width:130px; }
#v2-task-table td:nth-child(4) { min-width:140px; overflow-wrap:anywhere; }
#v2-task-table td:is(:nth-child(7),:nth-child(9)) { white-space:nowrap; }
.task-result button,.history-table button.replace-book { background:#175943; color:white;
  border-radius:8px; border:0; padding:7px 12px; cursor:pointer; }
.api-job {padding:12px 16px; background:var(--block-background-fill);border:1px solid var(--block-border-color);
 border-radius:10px;line-height:2;overflow-wrap:anywhere;}
.api-job progress {width:min(360px,85%);height:14px;accent-color:#26765d;vertical-align:middle;margin-inline-end:10px;}
.ws-downloads {display:flex; flex-wrap:wrap;gap:8px;}
.ws-downloads a {padding:8px 14px;border:1px solid #95b2a1;border-radius:8px;direction:ltr;}
.v2-editor-tools {gap:7px!important;}
.v2-editor-tools button,.v2-editor-tools input {padding:6px 10px;border:1px solid #9bb7a7;border-radius:7px;
 background:#fdfcf6;color:#25483c;font:inherit;max-width:160px;}
.ws-editor[data-pane="image"] .ws-pane:last-child,.ws-editor[data-pane="text"] .ws-pane:first-child {display:none;}
.ws-editor[data-pane="image"] .ws-panes,.ws-editor[data-pane="text"] .ws-panes {grid-template-columns:1fr;}
.ws-editor:fullscreen {background:#f4f5f0;padding:14px;overflow:auto;}
.ws-issue,.ws-line[data-low-confidence="1"] {text-decoration:underline dotted #bb8240;text-underline-offset:5px;}
.v2-quality {margin:9px 0;padding:8px;border:1px solid #e1d0a9;border-radius:8px;}
.v2-quality button {margin:5px;padding:5px 8px;background:#fbefd7;color:#714f16;border-radius:6px;}
.v2-pages {display:flex;gap:7px;overflow:auto;padding:5px;}
.v2-pages button {display:flex;flex-direction:column;align-items:center;min-width:46px;padding:5px;
 border:1px solid #b0c4b7;border-radius:6px;background:#f0f6ef;color:#29483e;cursor:pointer;}
.v2-pages button[aria-current="page"] {border:2px solid #c69537;}
.v2-pages img {height:62px;width:45px;object-fit:contain;}
.v2-line-crop {position:absolute;bottom:14px;inset-inline-end:14px;max-width:calc(100% - 28px);
 max-height:110px;border:2px solid #c69537;background:#fff;box-shadow:0 4px 14px #26362d40;pointer-events:none;}
html[data-waraqa-theme="dark"] .gradio-container {color-scheme:dark; --body-background-fill:#172722;
  --block-background-fill:#22362e; --panel-background-fill:#20312a; --body-text-color:#e9f2eb;
  --body-text-color-subdued:#c2d2c7; --block-label-text-color:#e0eee4; --block-title-text-color:#e0eee4;
  --background-fill-primary:#253a31; --background-fill-secondary:#294137; --input-background-fill:#2b4137;
  --input-background-fill-hover:#344c41; --input-background-fill-focus:#344c41; --input-border-color:#658273;
  --border-color-primary:#546f60; --block-border-color:#546f60; --block-info-text-color:#c5d7cb;}
html[data-waraqa-theme="dark"] body,
html[data-waraqa-theme="dark"] .gradio-container {background:#172722!important;color:#e9f2eb;}
html[data-waraqa-theme="dark"] .gradio-container :is(input,textarea) {color:#e9f2eb;}
html[data-waraqa-theme="dark"] .gradio-container .tab-wrapper button {color:#d8e8de;}
html[data-waraqa-theme="dark"] .gradio-container [role=tab][aria-selected=true] {color:#b9e6ce!important;}
html[data-waraqa-theme="dark"] #reader-status textarea {background:#2b4137;color:#eaf4ec;}
html[data-waraqa-theme="dark"] #ocr-settings {background:#22362e;}
html[data-waraqa-theme="dark"] .v2-nav {background:#22362e;}
html[data-waraqa-theme="dark"] .v2-nav button {color:#d6e9dc;}
html[data-waraqa-theme="dark"] .ws-text {color:#172e25;}
html[data-waraqa-theme="dark"] .ws-tools input[data-find],
html[data-waraqa-theme="dark"] .ws-tools input[data-replace] {color:#25483c;}
html[data-waraqa-theme="dark"] .ws-editor {color:#e0eee4;}
html[data-waraqa-theme="dark"] .v2-card {color:#e9f2eb;}
html[data-waraqa-theme="dark"] .history-table td {background:#263d32;color:#e8f1eb;}
html[data-waraqa-theme="dark"] .history-table th {background:#3b5a4b;color:#fff;}
.ws-dimensions { padding:12px 16px; border:1px solid #cbded5; border-radius:12px; background:#eef6f1; }
.ws-dimensions .ws-values { display:flex; flex-wrap:wrap; gap:8px 28px; color:#185341; font-weight:700; }
.ws-dimensions small {color:#385d52;}
.ws-dimensions strong {color:#84480e;}
body, body.dark, .gradio-container, .dark .gradio-container {
    color-scheme: light;
    --body-background-fill:#f4f5f0; --body-text-color:#1b312b; --body-text-color-subdued:#4d625b;
    --block-background-fill:#fffefa; --panel-background-fill:#f4f5f0;
    --background-fill-primary:#fffefa; --background-fill-secondary:#eff3ee;
    --block-border-color:#d9e2dc; --border-color-primary:#d9e2dc; --border-color-accent:#327363;
    --input-background-fill:#fff; --input-background-fill-focus:#fff; --input-background-fill-hover:#fff;
    --input-border-color:#cad8d2; --input-placeholder-color:#697a75;
    --block-title-text-color:#253e36; --block-label-text-color:#253e36;
    --block-label-background-fill:transparent; --block-title-background-fill:transparent;
    --block-info-text-color:#53665e; --block-shadow:none; --input-shadow:none;
    --button-secondary-background-fill:#edf3ef; --button-secondary-background-fill-hover:#e0ede6;
    --button-secondary-text-color:#214e42; --button-secondary-text-color-hover:#143f36;
    --button-secondary-border-color:#cfddd6;
    --button-primary-background-fill:#246553; --button-primary-background-fill-hover:#174b3c;
    --button-primary-text-color:#fff; --button-primary-text-color-hover:#fff;
    --color-accent:#216451; --color-accent-soft:#e0efe7; --link-text-color:#215747;
    --checkbox-label-text-color:#29483e; --checkbox-label-background-fill:#fffefa;
    --checkbox-label-background-fill-selected:#286855; --checkbox-label-text-color-selected:#fff;
    --checkbox-background-color:#fff; --checkbox-background-color-selected:#286855;
    --button-cancel-background-fill:#f9eae5; --button-cancel-text-color:#893d2e;
    --slider-color:#28715d; --accordion-text-color:#223b32;
    --table-even-background-fill:#f4f5f0; --table-odd-background-fill:#fffefa;
    background:#f4f5f0 !important; color:#1b312b;
}
.gradio-container {
    direction:rtl; font-family: Cairo,Tahoma,Arial,sans-serif !important;
    width:100% !important; max-width:1460px !important; margin:auto !important;
}
.gradio-container :is(input,textarea,button) { font-family:inherit; }
.gradio-container :is(input,textarea) { color:#1b312b; }
.gradio-container .block, .gradio-container label { text-align:right; }
.gradio-container .block { border-radius:12px; }
.gradio-container .ws-guided .ws-help {
    display:inline-grid; place-items:center; vertical-align:middle; flex:0 0 20px;
    width:20px; height:20px; min-width:20px; min-height:20px; padding:0;
    margin-inline-start:7px; border:1px solid #87b3a5; border-radius:50%;
    font:700 14px/1 Cairo,Tahoma,sans-serif; color:#175949; background:#eaf5ef;
    cursor:help; pointer-events:auto; box-shadow:none; position:relative; z-index:1;
}
.gradio-container .ws-help:is(:hover,:focus-visible,[aria-describedby]) {
    color:white; background:#205f50; border-color:#205f50;
}
.gradio-container .ws-help:focus-visible { outline:2px solid #b38137; outline-offset:2px; }
#ws-field-tip:not([hidden]) {
    position:fixed; z-index:2147483646; box-sizing:border-box;
    width:min(330px, calc(100vw - 24px)); max-height:calc(100dvh - 24px); overflow:auto;
    padding:12px 16px; border:1px solid #376856; border-radius:12px;
    background:#153f36; color:#fffef6; box-shadow:0 6px 22px #0d332736;
    font:500 14px/1.85 Cairo,Tahoma,sans-serif; text-align:right; overflow-wrap:anywhere;
}
#ws-field-tip bdi { display:inline-block; color:#f6d89c; font:600 13px/1.6 Consolas,monospace; }
.gradio-container .tab-wrapper button { font-size:15px; font-weight:650; color:#485f55; }
.gradio-container [role=tab][aria-selected=true] { color:#1a5848 !important; border-color:#28715d !important; }
.gradio-container .tabitem { padding-inline:0 !important; }
.studio-header {
    display:flex; align-items:center; gap:23px; padding:20px 32px; border-radius:18px;
    background:radial-gradient(ellipse at 12% 20%,#376857 0%,transparent 60%),#143f36;
    box-shadow:0 5px 18px #20443a12; text-align:right; direction:rtl;
}
.studio-header h1 { font-size:28px; line-height:1.5; margin:0 0 2px; font-weight:800; color:#fff; }
.studio-header p { margin:0; font-size:14px; color:#d8eee6; }
.book-emblem { width:50px; height:42px; display:flex; gap:3px; direction:ltr; align-items:center; }
.book-emblem::before, .book-emblem::after {
    content:""; width:23px; height:32px; background:#f4d99b; border-radius:3px 7px 1px 2px;
    transform:skewY(12deg); box-shadow:0 3px #1c4738,0 5px #f4d99b;
}
.book-emblem::after { transform:scaleX(-1) skewY(12deg); }
#library-row, .terminal-head, .reader-nav { align-items:center; }
#book-workspace:not(:has(.ws-editor)) { display:none !important; }
#book-workspace:has([data-revision="exports"]) #original-files { display:none !important; }
.gradio-container .row:not(.studio-ltr), .gradio-container .tab-wrapper, .gradio-container .tab-nav,
.gradio-container .wrap:not(.studio-ltr), #reader-status textarea, #book-library input,
.gradio-container .accordion button, .gradio-container .label-wrap { direction:rtl; }
.gradio-container .studio-ltr input, .gradio-container input[type=range],
.gradio-container .slider_input_container { direction:ltr; }
.gradio-container .wrap input[type=radio] { margin-inline-end:6px; }
.gradio-container .terminal-head button { flex:0 0 155px !important; }
.gradio-container footer { display:none !important; }
#ocr-settings { padding:16px 20px; border-radius:14px; background:#fffefa; }
#reader-status textarea { background:#eaf1eb; color:#245444; border:0; }
.studio-ltr input, .studio-ltr textarea,.studio-code textarea,.terminal textarea { direction:ltr; text-align:left; }
.studio-code textarea { font:13px/1.6 Consolas,monospace !important; }
.terminal textarea { font: 12px/1.65 Consolas, 'Courier New', monospace !important;
    background:#182e2a !important; color:#cee7d8 !important; border-radius: 9px;
    unicode-bidi: plaintext; }
.studio-empty {
    min-height: 140px; display: grid; place-items: center; border: 1px dashed #90a89c;
    border-radius: 12px; color: var(--body-text-color-subdued); text-align: center; padding: 18px;
}
.history-totals { display:flex; gap:12px; flex-wrap:wrap; direction:rtl; }
.history-totals div { display:flex; gap:16px; flex:1 1 185px; background:#e4efe7;
    align-items:center; border-radius:14px; padding:14px 20px; color:#20483b; }
.history-totals b { font-size:26px; color:#185341; }
.history-table { max-height:420px; overflow:auto; background:#fffefa; border-radius:12px; }
.history-table table { width:100%; border-collapse:collapse; margin:0; font-size:14px; }
.history-table :is(th,td) { padding:10px 12px; border:1px solid #dde5dc; vertical-align:top;
    color:#1b312b; text-align:right; max-width:330px; overflow-wrap:anywhere; }
.history-table th { position:sticky; top:0; background:#e4efe7; white-space:nowrap; z-index:1; }
.history-table tr:hover td { background:#f0f6ec; }
.ws-page-title { font-weight: 700; font-size: 16px; padding: 8px 0 12px; }
.ws-legend { display:flex; gap:12px; flex-wrap:wrap; font-size:12px; padding-bottom:14px; }
.ws-legend span { display:inline-flex; align-items:center; gap:5px; }
.ws-legend i { width:11px; height:11px; border-radius:3px; display:inline-block; }
.ws-panes { display:grid; grid-template-columns:minmax(0, calc(var(--ws-split,50%) - 8px)) minmax(0, 1fr); gap:16px; }
.ws-pane { position:relative; border:1px solid var(--border-color-primary); border-radius: 12px; overflow:hidden;
    min-width:0; background: var(--block-background-fill); }
.ws-pane h3 { padding:12px 16px; font-size:14px; margin:0; border-bottom:1px solid var(--border-color-primary); }
.ws-scroll { height:min(72vh, 850px); overflow:auto; padding:12px; }
.ws-image { position:relative; width:var(--ws-zoom,100%); margin:auto; direction:ltr;
    line-height:0; background:#fff; box-shadow:0 1px 5px #0002; }
.ws-image img { width:100%; height:auto; display:block; }
.ws-box {
    position:absolute !important; margin:0 !important; padding:0 !important;
    min-width:0 !important; min-height:0 !important; border:1.4px solid var(--role) !important;
    background:color-mix(in srgb, var(--role) var(--ws-tint,15%), transparent) !important;
    outline:0; cursor:pointer; border-radius:3px !important; box-shadow:none !important;
}
.ws-box:hover, .ws-box.ws-active {
    z-index:2; border:2px solid #d29229 !important;
    background:#f9bf5450 !important; box-shadow:0 0 0 2px #f7bd3f80 !important;
}
.ws-editor { text-align:right; color:#1b312b; direction:rtl; }
.ws-tools { display:flex; gap:22px; flex-wrap:wrap; margin:0 0 16px; }
.ws-tools label { display:inline-flex; align-items:center; gap:9px; font-size:13px; }
.ws-tools input { accent-color:#236455; direction:ltr; }
.ws-tools input[type=range] { width:110px; }
.ws-no-boxes .ws-box:not(.ws-active) { visibility:hidden; }
.ws-text { direction:rtl; padding:24px; line-height:2.2; font-size:19px; background:#fffdf5; }
.ws-separator { color:#53665e; white-space:pre-wrap; font-size:13px; padding:4px 8px 12px; text-align:center; }
.ws-line { display:inline; border-bottom:2px solid color-mix(in srgb,var(--role) 40%,transparent);
    padding:1px; cursor:text; box-decoration-break:clone; }
.ws-line:empty::before { content:"سطر فارغ"; color:#6c776f; font-size:14px; }
.ws-line.ws-active { background:#f8e2ad; border-color:#bb913f; }
.ws-edit { color:#172e25; white-space:pre-wrap; overflow-wrap:anywhere; font-size:inherit; line-height:inherit; }
.ws-heading { font-weight:800; font-size:1.16em; }
.ws-header,.ws-pagenum,.ws-footnote,.ws-marginalia { color:#4e465a; font-size:.88em; }
.ws-edit[contenteditable]:focus { background:#fff; outline:2px dashed #508472; }
.ws-edit::selection { background:#eacb75; color:#24322d; }
.ws-table { border-collapse:collapse; width:100%; margin: 5px 0 16px; }
.ws-table td { border:1px solid var(--border-color-primary); padding:5px; }
.ws-table-label { font-size:12px; font-weight:600; margin-top:15px; }
.ws-book { width:100%; height:78vh; border:1px solid var(--border-color-primary); background:#fff; border-radius:12px; }
@media (max-width: 820px) {
    #library-row > :first-child { flex-basis:100% !important; }
    .ws-panes { grid-template-columns:1fr; }
    .ws-scroll { height:54vh; }
    #ocr-settings { padding:10px; }
    .studio-header { padding:18px; }
    .studio-header h1 { font-size:23px; }
}
"""


def studio_style():
    cairo = FONTS_DIR / "Cairo.ttf"
    css = CSS
    if cairo.is_file():
        font_data = base64.b64encode(cairo.read_bytes()).decode("ascii")
        css = (
            "@font-face{font-family:Cairo;font-style:normal;font-weight:200 1000;"
            f"src:url(data:font/ttf;base64,{font_data}) format('truetype');font-display:swap;}}\n" + css
        )
        font = "Cairo"
    else:
        font = "Tahoma"
    theme = gr.themes.Soft(
        primary_hue="teal",
        secondary_hue="stone",
        neutral_hue="slate",
        font=[font, "Tahoma", "Arial", "sans-serif"],
        radius_size="md",
    ).set(
        body_background_fill="#f3f5f2",
        block_background_fill="#ffffff",
        panel_background_fill="#f3f5f2",
        block_label_background_fill="transparent",
        block_label_text_color="#43564e",
        block_title_background_fill="transparent",
        block_title_text_color="#43564e",
        block_border_color="#d9e2dc",
        button_primary_background_fill="#2f6b5e",
        button_primary_background_fill_hover="#24564b",
        button_primary_text_color="#ffffff",
    )

    return theme, css
