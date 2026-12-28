"""Studio controls for the isolated loopback service."""

import os
import subprocess
import time

import httpx

from web import config
from web.core.book_manager import read_json

from .configuration import API_PORT, BASE_URL, KEY_FILE, PRIVATE
from .server import CONTROL, INSTANCE


def health():
    try:
        with httpx.Client(trust_env=False, timeout=3) as client:
            info = client.get(BASE_URL + "/health").json()
        if info.get("instance") == INSTANCE and info.get("service") == "waraqa":
            return info
        return {"foreign": True}
    except (ValueError, httpx.HTTPError):
        return {}


def admin(action, **params):
    data = read_json(CONTROL)
    if data.get("port") != API_PORT or health().get("instance") != INSTANCE:
        raise ValueError("الخدمة الحالية تتبع مساحة عمل أخرى.")
    with httpx.Client(trust_env=False, timeout=5) as client:
        response = client.post(
            BASE_URL + "/internal/" + action, params=params, headers={"X-Waraqa-Control": data["token"]}
        )
        response.raise_for_status()
        return response.json()


def start():
    status = health()
    if status.get("foreign"):
        raise ValueError(f"المنفذ {API_PORT} مستخدم في مساحة عمل أخرى.")
    if status:
        return "الخدمة تعمل."
    PRIVATE.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update(PYTHONUTF8="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    with (PRIVATE / "server.log").open("ab") as log:
        child = subprocess.Popen(
            [config.PYTHON, "-u", "-m", "web.api.server"],
            cwd=config.ROOT_DIR,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    for _ in range(120):
        if child.poll() is not None:
            raise ValueError("تعذّر بدء الخدمة. راجع سجل server.log في مجلد API الخاص.")
        if health().get("instance") == INSTANCE:
            return "بدأت خدمة الاستخراج المحلية."
        time.sleep(0.25)
    raise ValueError("تأخر بدء الخدمة. حدّث الحالة للتحقق.")


def stop():
    if not health():
        return "الخدمة متوقفة."
    admin("stop")
    for _ in range(80):
        if not CONTROL.exists() and not health():
            return "توقفت الخدمة."
        time.sleep(0.25)
    raise ValueError("الخدمة تُنهي الطلب الجاري. حدّث الحالة لاحقاً.")


def restart():
    stop()
    return start()


def cancel_job(key):
    if not key:
        return "اختر طلباً جارياً أو منتظراً."
    result = admin("cancel", id=key)
    return "أُلغي الطلب." if result["status"] == "cancelled" else "طُلب الإلغاء عند نقطة التوقف التالية."


def status():
    current = health()
    key = "مفعّل" if KEY_FILE.is_file() else "غير مفعّل"
    if not current:
        return f"الخدمة متوقفة · المفتاح {key}", [], []
    if current.get("foreign"):
        return "المنفذ مستخدم في مساحة أخرى.", [], []
    state = "جاهز" if current["ready"] else "افحص ملفات النموذج"
    info = admin("stats")
    model = ", ".join(info["models"]) or "يُحمّل عند أول طلب OCR"
    summary = (
        f"الخدمة تعمل · المحرك {state} · المفتاح {key}\n"
        f"النموذج المحدد {current['model']} · المحمّل {model}\n"
        f"طلبات {info['requests']} · ناجحة {info['succeeded']} · فاشلة {info['failed']} · "
        f"صفحات {info['pages']} · جارية {info['active']} · منتظرة {info['queued']}\n"
        f"متوسط الزمن {info['average_seconds'] or 0} ث · صفحات/دقيقة {info['pages_per_minute'] or 0} · "
        f"RAM {info['ram_mb']} MB · المتاح {info['available_mb']} MB"
    )
    return summary, info.get("jobs", []), info["recent"]


def probe(key):
    text = "اختبار اتصال ورقة"
    with httpx.Client(trust_env=False, timeout=15) as client:
        response = client.put(
            BASE_URL + "/process",
            content=text.encode(),
            headers={"X-Filename": "test.txt", "Content-Type": "text/plain", "Authorization": "Bearer " + key.strip()},
        )
        if response.status_code == 401:
            return "تحقق من مفتاح API."
        response.raise_for_status()
        if response.json()[0]["page_content"] != text:
            return "نتيجة الاختبار غير مطابقة."
    return "نجح الاتصال واسترجاع النص العربي."
