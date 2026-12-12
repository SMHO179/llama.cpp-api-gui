"""دریافت فهرست مدلها در یک Thread جداگانه.

رابط نباید هنگام انتظار پاسخ سرور قفل شود، بنابراین درخواست HTTP درون
QThread انجام میشود و نتایج تنها از طریق Signal به رابط میرسند.
توابع خالص این ماژول (ساخت آدرس و استخراج شناسهها) مستقل از Qt تست میشوند.
"""

import requests

from urllib.parse import urlsplit, urlunsplit

from PyQt6.QtCore import QThread, pyqtSignal


CHAT_COMPLETIONS_SUFFIX = "/chat/completions"
REQUEST_TIMEOUT = 10


def build_models_url(api_url: str) -> str:
    """آدرس ``/models`` را از آدرس ``/chat/completions`` میسازد.

    آدرس مدلها باید همان میزبان و پورت پروژه را حفظ کند؛ تنها انتهای مسیر
    تغییر میکند. در غیر این صورت خطا میدهیم تا اشتباه پیکربندی بیصدا نماند.
    """

    parsed = urlsplit(api_url.strip())
    path = parsed.path

    if not path.endswith(CHAT_COMPLETIONS_SUFFIX):
        raise ValueError("آدرس API باید به /chat/completions ختم شود.")

    models_path = path[:-len(CHAT_COMPLETIONS_SUFFIX)] + "/models"

    return urlunsplit((parsed.scheme, parsed.netloc, models_path, "", ""))


def extract_model_ids(payload) -> list[str]:
    """تنها شناسههای معتبر مدل را از پاسخ OpenAI جدا میکند.

    سرور ممکن است موارد ناقص یا غیررشتهای برگرداند؛ فیلتر کردن آنها مانع
    نمایش اطلاعات نادرست در فهرست مدلها میشود.
    """

    if not isinstance(payload, dict):
        raise ValueError("پاسخ نامعتبری از سرور مدلها دریافت شد.")

    data = payload.get("data")

    if not isinstance(data, list):
        raise ValueError("پاسخ نامعتبری از سرور مدلها دریافت شد.")

    return [
        item["id"]
        for item in data
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    ]


class ModelsWorker(QThread):
    """دریافتکنندهٔ غیرهمزمان فهرست مدلها."""

    models_received = pyqtSignal(list)
    error = pyqtSignal(str)

    def __init__(self, api_url, parent=None):
        super().__init__(parent)
        self.api_url = api_url

    def run(self):
        """درخواست را در Thread جدا اجرا و نتیجه را Signal میدهد."""

        try:
            models_url = build_models_url(self.api_url)

            response = requests.get(models_url, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()

            models = extract_model_ids(response.json())
            self.models_received.emit(models)

        except requests.Timeout:
            self.error.emit("زمان درخواست دریافت مدلها به سر رسید.")
        except requests.ConnectionError:
            self.error.emit("نمیتوان به سرور llama.cpp متصل شد.")
        except requests.HTTPError as error:
            details = ""

            if error.response is not None:
                details = error.response.text[:500]

            self.error.emit(
                f"خطای HTTP هنگام دریافت مدلها:\n{details or error}"
            )
        except (requests.RequestException, ValueError, TypeError) as error:
            self.error.emit(f"خطا در دریافت مدلها: {error}")
