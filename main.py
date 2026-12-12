"""رابط گرافیکی گفتگو با llama.cpp از طریق API سازگار با OpenAI.

ساختار کد بهگونهای چیده شده که ارسال پیام، تجزیهٔ دستورات و تماسهای شبکه
هر کدام در جای جداگانه انجام شوند؛ رابط تنها این بخشها را بههم متصل میکند.
"""

import sys
import html
import requests
import markdown
import bleach

from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTextBrowser,
    QPlainTextEdit,
    QPushButton,
    QLabel,
    QLineEdit,
    QMessageBox,
    QFileDialog,
)

from commands.registry import Command, CommandRegistry
from commands.completer import CommandInput
from commands.dispatcher import CommandDispatcher
from workers.api_worker import ModelsWorker
from syntax_highlight import highlight_code_blocks, language_from_extension


# ==================================================
# پیکربندی برنامه
# ==================================================

API_URL = "http://127.0.0.1:8080/v1/chat/completions"
MODEL = "local-model"

SYSTEM_PROMPT = """
You are a helpful AI assistant.
Answer in the language used by the user.
Use Markdown formatting when appropriate.
For code, always use fenced code blocks.
"""

# پارامترهای تولید متن
GENERATION_CONFIG = {
    "temperature": 0.7,
    "top_p": 0.9,
    "top_k": 40,
    "min_p": 0.05,
    "repeat_penalty": 1.1,
    "max_tokens": 1024,
}

# بودجهٔ تقریبی Context.
# توجه: این مقدار، اندازهٔ واقعی Context در llama.cpp نیست.
CONTEXT_BUDGET = 8192

# بخشی از بودجه را برای پاسخ مدل نگه میداریم.
RESPONSE_RESERVE = GENERATION_CONFIG["max_tokens"]

# فقط فرمتهای متنی برای دستور /read پذیرفته میشوند.
TEXT_FILE_EXTENSIONS = {
    ".txt", ".md", ".py", ".go",
    ".json", ".yaml", ".yml", ".log",
}

# جلوگیری از قرار گرفتن یک فایل خیلی بزرگ در ورودی چت.
MAX_READ_FILE_BYTES = 512 * 1024

TEXT_FILE_FILTER = (
    "Text files (*.txt *.md *.py *.go *.json *.yaml *.yml *.log);;"
    "All files (*)"
)


# ==================================================
# موتور Markdown
# ==================================================

# تگهای HTML مجاز پس از تبدیل Markdown.
# جلوگیری از نمایش HTML دلخواه، مانع تزریق اسکریپت توسط متن مدل میشود.
ALLOWED_TAGS = set(bleach.sanitizer.ALLOWED_TAGS) | {
    "p", "pre", "code",
    "h1", "h2", "h3", "h4",
    "hr", "br",
    "blockquote",
    "table", "thead", "tbody",
    "tr", "th", "td",
    "ul", "ol", "li",
    "del", "input",
}

ALLOWED_ATTRIBUTES = {
    "a": ["href", "title"],
    "code": ["class"],
    "pre": ["class"],
    "input": ["type", "checked", "disabled"],
}


def render_markdown(content):
    """تبدیل Markdown به HTML امن و رنگی برای نمایش در تاریخچه.

    پاکسازی با bleach ضروری است چون متن مدل میتواند شامل HTML یا اسکریپت
    باشد و نباید در رابط اجرا شود. رنگبندی کدها پس از پاکسازی انجام میگردد
    تا تنها تگهای span اضافه شود و امنیت HTML حفظ بماند.
    """

    converted = markdown.markdown(
        content,
        extensions=[
            "fenced_code",
            "tables",
            "sane_lists",
        ],
    )

    safe_html = bleach.clean(
        converted,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        protocols={"http", "https", "mailto"},
        strip=True,
    )

    return highlight_code_blocks(safe_html)


# ==================================================
# مدیریت Context
# ==================================================

def estimate_tokens(text):
    """تخمین تقریبی تعداد توکنها.

    این فقط یک تخمین است؛ شمارش واقعی به tokenizer مدل بستگی دارد.
    """

    return max(1, len(text) // 4)


def trim_messages(messages):
    """کاهش تاریخچه در صورت تجاوز از بودجهٔ تقریبی Context.

    System Prompt همیشه حفظ میشود و قدیمیترین جفت user/assistant حذف میگردد.
    """

    result = list(messages)

    available_budget = (
        CONTEXT_BUDGET - RESPONSE_RESERVE
    )

    def total_tokens():
        return sum(
            estimate_tokens(message["content"])
            for message in result
        )

    while total_tokens() > available_budget:

        if len(result) <= 3:
            break

        if (
            result[1]["role"] == "user"
            and result[2]["role"] == "assistant"
        ):
            del result[1:3]
        else:
            del result[1]

    return result


# ==================================================
# Worker مربوط به ارسال پیام
# ==================================================

class ChatWorker(QThread):

    finished_response = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, api_url, model, messages, config=None):
        super().__init__()

        self.api_url = api_url
        self.model = model
        self.messages = messages

        # تنظیمات یک کپی از رابط میگیریم تا دستور /temperature نتواند
        # حالت سراسری ماژول را تغییر دهد.
        self.config = config if config is not None else GENERATION_CONFIG

    def run(self):

        try:
            with requests.Session() as session:

                payload = {
                    "model": self.model,
                    "messages": self.messages,
                    **self.config,
                    "stream": False,
                }

                response = session.post(
                    self.api_url,
                    json=payload,
                    timeout=(10, 300),
                )

                response.raise_for_status()

                data = response.json()

            choices = data.get("choices")

            if not isinstance(choices, list) or not choices:
                raise ValueError("The API returned no choices.")

            message = choices[0].get("message", {})
            answer = message.get("content")

            if not isinstance(answer, str):
                raise ValueError("Invalid response content.")

            self.finished_response.emit(answer)

        except requests.Timeout:
            self.error.emit(
                "Request timed out.\n"
                "The model took too long to respond."
            )

        except requests.ConnectionError:
            self.error.emit(
                "Cannot connect to llama.cpp.\n"
                "Check whether the server is running."
            )

        except requests.HTTPError as e:

            details = ""

            if e.response is not None:
                details = e.response.text[:1500]

            self.error.emit(
                f"HTTP Error:\n{e}\n\n{details}"
            )

        except requests.RequestException as e:
            self.error.emit(str(e))

        except (ValueError, KeyError, TypeError) as e:
            self.error.emit(
                f"Invalid API response:\n{e}"
            )


# ==================================================
# Worker مربوط به تست اتصال
# ==================================================

class ConnectionWorker(QThread):

    success = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(self, api_url):
        super().__init__()
        self.api_url = api_url

    def run(self):

        try:
            parsed = urlsplit(self.api_url)

            # تبدیل /v1/chat/completions به /v1/models
            path = parsed.path

            suffix = "/chat/completions"

            if path.endswith(suffix):
                path = path[:-len(suffix)] + "/models"

            else:
                raise ValueError(
                    "Expected an endpoint ending with "
                    "/chat/completions."
                )

            models_url = urlunsplit((
                parsed.scheme,
                parsed.netloc,
                path,
                "",
                "",
            ))

            response = requests.get(
                models_url,
                timeout=5,
            )

            response.raise_for_status()

            self.success.emit()

        except (requests.RequestException, ValueError) as e:
            self.error.emit(str(e))


# ==================================================
# پنجرهٔ اصلی
# ==================================================

class ChatWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("llama.cpp-api-gui")
        self.resize(1000, 750)

        self.messages = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            }
        ]

        # Registry فقط دستورات را نگه میدارد و Dispatcher اجرای آنها را
        # از رابط جدا میکند؛ رابط تنها Handlerها را فراهم مینماید.
        self.command_registry = CommandRegistry()
        self.command_dispatcher = CommandDispatcher(
            self.command_registry,
            self.append_command_output,
        )
        self.models_worker = None

        # تنظیمات تولید بهصورت کپی نگهداری میشوند تا تغییر temperature
        # روی حالت سراسری ماژول اثر نگذارد.
        self.generation_config = dict(GENERATION_CONFIG)

        self.register_commands()

        self.worker = None
        self.connection_worker = None

        self.pending_message = None

        # پیامهای رندرشده جداگانه نگهداری میشوند تا بازسازی سند ساده باشد.
        self.chat_entries = []

        self.init_ui()

    # --------------------------------------------------
    # رابط کاربری
    # --------------------------------------------------

    def init_ui(self):

        central = QWidget()
        self.setCentralWidget(central)

        layout = QVBoxLayout(central)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # سربرگ
        header = QHBoxLayout()

        title = QLabel("llama.cpp-api-gui")
        title.setStyleSheet(
            "font-size: 24px; font-weight: bold;"
        )

        self.status = QLabel("● Disconnected")
        self.status.setStyleSheet("color: #f87171;")

        header.addWidget(self.status)
        header.addStretch()
        header.addWidget(title)

        layout.addLayout(header)

        # تنظیمات API
        settings = QHBoxLayout()

        self.api_input = QLineEdit(API_URL)
        self.api_input.setPlaceholderText("API URL")

        self.model_input = QLineEdit(MODEL)
        self.model_input.setPlaceholderText("Model")

        self.test_button = QPushButton("Test")
        self.test_button.clicked.connect(
            self.test_connection
        )

        settings.addWidget(self.api_input, 3)
        settings.addWidget(self.model_input, 1)
        settings.addWidget(self.test_button)

        layout.addLayout(settings)

        # تاریخچهٔ گفتگو
        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)
        self.chat.setOpenLinks(True)
        self.chat.setReadOnly(True)

        self.chat.setPlaceholderText(
            "Conversation starts here..."
        )

        layout.addWidget(self.chat, 1)

        # ورودی
        input_layout = QHBoxLayout()

        # CommandInput همان QPlainTextEdit قبلی است با قابلیت تکمیل دستورات.
        self.input = CommandInput(self.command_registry)
        self.input.setPlaceholderText(
            "پیامت را بنویس...  (برای دستورات / بنویس)"
        )
        self.input.setMaximumHeight(110)

        # Enter دستور را اجرا میکند، Ctrl+Enter پیام عادی میفرستد.
        self.input.command_submitted.connect(
            self.execute_command
        )
        self.input.message_submitted.connect(
            self.send_message
        )

        self.send_button = QPushButton("Send")
        self.send_button.setMinimumWidth(100)

        # lambda مانع آن میشود که پارامتر bool سیگنال clicked بهعنوان متن پیام
        # به send_message داده شود.
        self.send_button.clicked.connect(
            lambda: self.send_message()
        )

        # ترتیب اضافه کردن ویجتها تعیینکنندهٔ چیدمان است: ورودی در چپ و
        # دکمهٔ Send در راست قرار میگیرند تا با جهت راستچین رابط هماهنگ باشد.
        input_layout.addWidget(self.input)
        input_layout.addWidget(self.send_button)

        layout.addLayout(input_layout)

        # استایلها
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #18181b;
                color: #e4e4e7;
            }

            QTextBrowser, QPlainTextEdit, QLineEdit {
                background-color: #27272a;
                border: 1px solid #3f3f46;
                border-radius: 8px;
                padding: 10px;
                color: #fafafa;
                selection-background-color: #52525b;
            }

            QPushButton {
                background-color: #3f3f46;
                border: none;
                border-radius: 8px;
                padding: 10px 18px;
                color: white;
            }

            QPushButton:hover {
                background-color: #52525b;
            }

            QPushButton:disabled {
                color: #71717a;
                background-color: #27272a;
            }
        """)

        # استایل سند Markdown
        self.chat.document().setDefaultStyleSheet("""
            body {
                color: #e4e4e7;
                font-family: AradVF;
                font-size: 10pt;
            }

            h1, h2, h3, h4 {
                color: #fafafa;
            }

            p, li, blockquote {
                line-height: 1.5;
            }

            a {
                color: #60a5fa;
            }

            pre {
                background-color: #09090b;
                border: 1px solid #3f3f46;
                border-radius: 8px;
                padding: 10px;
                direction: ltr;
            }

            code {
                background-color: #3f3f46;
                color: #a5f3fc;
                font-family: Consolas;
            }

            pre code {
                background-color: transparent;
                color: #e4e4e7;
            }

            blockquote {
                border-left: 3px solid #71717a;
                padding-left: 10px;
                color: #a1a1aa;
            }

            table {
                border-collapse: collapse;
            }

            th, td {
                border: 1px solid #52525b;
                padding: 6px;
            }

            th {
                background-color: #3f3f46;
            }

            hr {
                border: 1px solid #3f3f46;
            }
        """)

    # --------------------------------------------------
    # سیستم دستورات
    # --------------------------------------------------

    def register_commands(self):
        """همه دستورات داخلی را در Registry ثبت میکند.

        افزودن دستور جدید تنها با اضافه کردن یک ``register`` در همینجا انجام
        میشود؛ نه ورودی چت و نه Dispatcher نیاز به تغییر دارند.
        """

        self.command_registry.register(Command(
            name="/help",
            description="نمایش فهرست دستورات",
            usage="/help",
            handler=self.cmd_help,
        ))
        self.command_registry.register(Command(
            name="/clear",
            description="پاک کردن تاریخچه نمایشی",
            usage="/clear",
            handler=self.cmd_clear,
        ))
        self.command_registry.register(Command(
            name="/reset",
            description="شروع گفتگوی جدید",
            usage="/reset",
            handler=self.cmd_reset,
        ))
        self.command_registry.register(Command(
            name="/model",
            description="نمایش یا تغییر مدل",
            usage="/model [name]",
            handler=self.cmd_model,
        ))
        self.command_registry.register(Command(
            name="/models",
            description="دریافت فهرست مدلها از API",
            usage="/models",
            handler=self.cmd_models,
        ))
        self.command_registry.register(Command(
            name="/system",
            description="نمایش یا تغییر System Prompt",
            usage="/system [text]",
            handler=self.cmd_system,
        ))
        self.command_registry.register(Command(
            name="/temperature",
            description="نمایش یا تغییر Temperature",
            usage="/temperature [0-2]",
            handler=self.cmd_temperature,
        ))
        self.command_registry.register(Command(
            name="/context",
            description="نمایش وضعیت تقریبی Context",
            usage="/context",
            handler=self.cmd_context,
        ))
        self.command_registry.register(Command(
            name="/stats",
            description="نمایش آمار گفتگو",
            usage="/stats",
            handler=self.cmd_stats,
        ))
        self.command_registry.register(Command(
            name="/copy",
            description="کپی آخرین پاسخ دستیار",
            usage="/copy",
            handler=self.cmd_copy,
        ))
        self.command_registry.register(Command(
            name="/read",
            description="قرار دادن محتوای یک فایل متنی در ورودی",
            usage="/read",
            handler=self.cmd_read,
        ))

    def execute_command(self, raw_command):
        """پیام اسلش را به Dispatcher میسپارد."""

        self.command_dispatcher.execute(raw_command)

    @staticmethod
    def require_no_arguments(arguments, usage):
        """جلوگیری از آرگومان اضافی برای دستوراتی که آرگومان ندارند."""

        if arguments:
            raise ValueError(
                f"این دستور آرگومانی نمیپذیرد.\nکاربرد: {usage}"
            )

    @staticmethod
    def require_single_argument(arguments, usage):
        """دقیقاً یک آرگومان میخواهد و آن را برمیگرداند."""

        if len(arguments) != 1:
            raise ValueError(
                f"یک آرگومان لازم است.\nکاربرد: {usage}"
            )

        return arguments[0]

    def cmd_help(self, arguments):
        self.require_no_arguments(arguments, "/help")

        lines = ["دستورات موجود:", ""]

        for command in self.command_registry.all():
            lines.append(f"{command.name}  —  {command.description}")
            lines.append(f"    کاربرد: {command.usage}")

        lines.append("")
        lines.append("با تایپ / فهرست پیشنهادها ظاهر میشود.")

        self.append_command_output("\n".join(lines))

    def cmd_clear(self, arguments):
        self.require_no_arguments(arguments, "/clear")

        # فقط تاریخچهٔ نمایشی پاک میشود؛ تاریخچهٔ واقعی API دستنخورده میماند.
        self.chat_entries.clear()
        self.rebuild_chat()

    def cmd_reset(self, arguments):
        self.require_no_arguments(arguments, "/reset")

        if self.worker and self.worker.isRunning():
            self.append_command_output(
                "تا پایان پاسخ فعلی، شروع گفتگوی جدید ممکن نیست."
            )
            return

        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.pending_message = None
        self.chat_entries.clear()
        self.input.clear()
        self.rebuild_chat()

    def cmd_model(self, arguments):
        if not arguments:
            model = self.model_input.text().strip() or "(تنظیم نشده)"
            self.append_command_output(f"مدل فعلی: {model}")
            return

        model = self.require_single_argument(arguments, "/model [name]")

        if not model:
            raise ValueError("نام مدل نمیتواند خالی باشد.")

        self.model_input.setText(model)
        self.append_command_output(f"مدل فعلی به {model} تنظیم شد.")

    def cmd_models(self, arguments):
        self.require_no_arguments(arguments, "/models")

        # جلوگیری از ایجاد درخواست تکراری هنگام کلیکها یا فشارهای متعدد.
        if self.models_worker and self.models_worker.isRunning():
            self.append_command_output("درخواست دریافت مدلها در حال اجراست.")
            return

        api_url = self.api_input.text().strip()

        if not api_url:
            self.append_command_output("ابتدا آدرس API را وارد کنید.")
            return

        self.append_command_output("در حال دریافت فهرست مدلها...")

        self.models_worker = ModelsWorker(api_url)
        self.models_worker.models_received.connect(
            self.on_models_received
        )
        self.models_worker.error.connect(
            self.on_models_error
        )
        self.models_worker.finished.connect(
            self.on_models_finished
        )
        self.models_worker.start()

    def on_models_received(self, models):
        """نمایش نتیجهٔ موفق دریافت مدلها در تاریخچهٔ نمایشی."""

        if not models:
            self.append_command_output("هیچ مدلی از سرور دریافت نشد.")
            return

        lines = ["مدلهای موجود:"]
        lines.extend(f"- {model}" for model in models)
        lines.append("")
        lines.append("برای تغییر مدل: /model <name>")

        self.append_command_output("\n".join(lines))

    def on_models_error(self, message):
        self.append_command_output(f"خطا: {message}")

    def on_models_finished(self):
        # آزادسازی مرجع Worker پس از اتمام تا درخواست بعدی بتواند شروع شود.
        self.models_worker = None

    def cmd_system(self, arguments):
        if not arguments:
            prompt = self.messages[0]["content"]
            self.append_command_output(f"System Prompt فعلی:\n{prompt}")
            return

        # چون آرگومانها با فاصله جدا شدهاند، پیوستن دوباره متن اصلی
        # کاربر را باز میسازد.
        prompt = " ".join(arguments)

        if self.messages and self.messages[0]["role"] == "system":
            self.messages[0]["content"] = prompt
        else:
            self.messages.insert(0, {"role": "system", "content": prompt})

        self.append_command_output("System Prompt بهروز شد.")

    def cmd_temperature(self, arguments):
        if not arguments:
            value = self.generation_config["temperature"]
            self.append_command_output(f"Temperature فعلی: {value}")
            return

        raw_value = self.require_single_argument(
            arguments, "/temperature [0-2]"
        )

        try:
            value = float(raw_value)
        except ValueError as error:
            raise ValueError("Temperature باید عدد باشد.") from error

        if not 0.0 <= value <= 2.0:
            raise ValueError("Temperature باید بین 0 و 2 باشد.")

        self.generation_config["temperature"] = value
        self.append_command_output(f"Temperature به {value} تنظیم شد.")

    def cmd_context(self, arguments):
        self.require_no_arguments(arguments, "/context")

        total = sum(
            estimate_tokens(message["content"])
            for message in self.messages
        )
        budget = CONTEXT_BUDGET - RESPONSE_RESERVE
        percent = min(100, round(total / budget * 100)) if budget else 0

        self.append_command_output(
            f"تخمین مصرف Context: {total} توکن از {budget} توکن "
            f"(%{percent})\n"
            f"تعداد پیامها: {len(self.messages)}\n"
            "تعداد واقعی توکنها به tokenizer مدل بستگی دارد."
        )

    def cmd_stats(self, arguments):
        self.require_no_arguments(arguments, "/stats")

        user_count = sum(
            1 for message in self.messages if message["role"] == "user"
        )
        assistant_count = sum(
            1 for message in self.messages if message["role"] == "assistant"
        )
        characters = sum(
            len(message["content"]) for message in self.messages
        )

        self.append_command_output(
            f"پیامهای کاربر: {user_count}\n"
            f"پاسخهای دستیار: {assistant_count}\n"
            f"مجموع نویسهها: {characters}"
        )

    def cmd_copy(self, arguments):
        self.require_no_arguments(arguments, "/copy")

        answer = next(
            (
                message["content"]
                for message in reversed(self.messages)
                if message["role"] == "assistant"
            ),
            None,
        )

        if not answer:
            self.append_command_output("هنوز پاسخی از دستیار وجود ندارد.")
            return

        QApplication.clipboard().setText(answer)
        self.append_command_output("آخرین پاسخ دستیار کپی شد.")

    def cmd_read(self, arguments):
        self.require_no_arguments(arguments, "/read")

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "انتخاب فایل متنی",
            "",
            TEXT_FILE_FILTER,
        )

        # انصراف کاربر خطا نیست و نباید پیام هشدار نشان دهد.
        if not file_path:
            return

        path = Path(file_path)

        if path.suffix.lower() not in TEXT_FILE_EXTENSIONS:
            self.append_command_output(
                "تنها فرمتهای txt, md, py, go, json, yaml, yml و log مجازاند."
            )
            return

        try:
            size = path.stat().st_size
        except OSError as error:
            self.append_command_output(
                f"دسترسی به فایل ممکن نیست: {error}"
            )
            return

        if size > MAX_READ_FILE_BYTES:
            self.append_command_output(
                f"حجم فایل ({size} بایت) بیش از حد مجاز "
                f"({MAX_READ_FILE_BYTES} بایت) است."
            )
            return

        try:
            content = self.read_text_file(path)
        except (OSError, ValueError) as error:
            self.append_command_output(f"خواندن فایل ممکن نیست: {error}")
            return

        # محتوا فقط در ورودی قرار میگیرد و ارسال آن بر عهدهٔ کاربر است.
        self.input.setPlainText(content)
        self.input.hide_popup()

        # زبان واقعی فایل از روی پسوند مشخص میشود تا رنگبندی دقیقتر از
        # تشخیص خودکار متن باشد.
        self.input.set_code_language(
            language_from_extension(path.suffix)
        )

        cursor = self.input.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.input.setTextCursor(cursor)
        self.input.setFocus()

    @staticmethod
    def read_text_file(path):
        """متن فایل را با رمزگذاریهای رایج میخواند.

        ``utf-8-sig`` علامت BOM را حذف میکند و ``cp1256`` متون فارسی ذخیرهشده
        در ویندوز را پوشش میدهد. خطای رمزگذاری بیصدا نادیده گرفته نمیشود.
        """

        last_error = None

        for encoding in ("utf-8-sig", "cp1256"):
            try:
                return path.read_text(encoding=encoding)
            except UnicodeError as error:
                last_error = error

        raise ValueError(f"رمزگذاری فایل قابل تشخیص نیست: {last_error}")

    # --------------------------------------------------
    # نمایش پیامها با Markdown
    # --------------------------------------------------

    def append_message(self, role, content):

        if role == "user":
            name = "You"
            color = "#60a5fa"

        else:
            name = "Assistant"
            color = "#4ade80"

        rendered_content = render_markdown(content)
        safe_name = html.escape(name)

        self.append_entry(
            f"""
            <div>
                <p style="color:{color}; font-weight:bold;">
                    {safe_name}
                </p>
                <div>{rendered_content}</div>
                <hr/>
            </div>
            """
        )

    def append_command_output(self, text):
        """خروجی دستورها را با استایلی متمایز به تاریخچهٔ نمایشی میافزاید.

        جدا نگه داشتن خروجی دستور از پیامهای گفتگو باعث میشود دستورها در
        تاریخچهٔ واقعی API قرار نگیرند و به مدل ارسال نشوند.
        """

        safe_text = html.escape(text).replace("\n", "<br>")

        self.append_entry(
            """
            <div>
                <p style="color:#a1a1aa; font-weight:bold;">Command</p>
                <div style="color:#d4d4d8;">%s</div>
                <hr/>
            </div>
            """ % safe_text
        )

    def append_entry(self, entry_html):
        """ورودی جدید را تنها در انتهای سند چت درج میکند.

        بازسازی کامل HTML در هر پیام با طولانی شدن گفتگو هزینهای رو به رشد
        دارد؛ درج تکهٔ جدید با QTextCursor همان نتیجه را با هزینهای ثابت میدهد.
        لیست chat_entries هم نگهداری میشود تا پاکسازی و حذف آخرین ورودی
        (هنگام خطای API) ساده بماند.
        """

        self.chat_entries.append(entry_html)

        cursor = self.chat.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertHtml(entry_html)

        scrollbar = self.chat.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def rebuild_chat(self):
        """سند تاریخچه را از لیست ورودیها باز میسازد."""

        self.chat.setHtml(
            "<html><body>"
            + "".join(self.chat_entries)
            + "</body></html>"
        )

        scrollbar = self.chat.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    # --------------------------------------------------
    # ارسال پیام
    # --------------------------------------------------

    def send_message(self, text=None):
        """پیام کاربر را به API میفرستد.

        پارامتر ``text`` برای سیگنال Ctrl+Enter است؛ دکمهٔ Send بدون آرگومان
        فراخوانده میشود و متن را از ورودی میخواند.
        """

        if not isinstance(text, str):
            text = self.input.toPlainText().strip()
        else:
            text = text.strip()

        if not text:
            return

        if self.worker and self.worker.isRunning():
            return

        api_url = self.api_input.text().strip()
        model = self.model_input.text().strip()

        if not api_url or not model:
            QMessageBox.warning(
                self,
                "Invalid Settings",
                "API URL and model are required.",
            )
            return

        self.pending_message = {
            "role": "user",
            "content": text,
        }

        self.append_message("user", text)
        self.input.clear()

        request_messages = (
            self.messages + [self.pending_message]
        )
        request_messages = trim_messages(request_messages)

        self.send_button.setEnabled(False)
        self.test_button.setEnabled(False)

        self.status.setText("● Thinking...")
        self.status.setStyleSheet("color: #facc15;")

        self.worker = ChatWorker(
            api_url,
            model,
            request_messages,
            self.generation_config,
        )

        self.worker.finished_response.connect(self.on_response)
        self.worker.error.connect(self.on_error)
        self.worker.finished.connect(self.on_finished)

        self.worker.start()

    # --------------------------------------------------
    # پاسخ موفق
    # --------------------------------------------------

    def on_response(self, answer):

        self.messages.append(self.pending_message)

        self.messages.append({
            "role": "assistant",
            "content": answer,
        })

        self.append_message("assistant", answer)

        self.pending_message = None

    # --------------------------------------------------
    # مدیریت خطا
    # --------------------------------------------------

    def on_error(self, message):

        QMessageBox.warning(self, "API Error", message)

        if self.pending_message:
            self.input.setPlainText(
                self.pending_message["content"]
            )

        if self.chat_entries:
            self.chat_entries.pop()
            self.rebuild_chat()

        self.pending_message = None

        self.status.setText("● Error")
        self.status.setStyleSheet("color: #f87171;")

    # --------------------------------------------------
    # اتمام Worker
    # --------------------------------------------------

    def on_finished(self):

        self.send_button.setEnabled(True)
        self.test_button.setEnabled(True)

        if self.status.text() != "● Error":
            self.status.setText("● Connected")
            self.status.setStyleSheet("color: #4ade80;")

        self.worker = None

    # --------------------------------------------------
    # تست اتصال
    # --------------------------------------------------

    def test_connection(self):

        if (
            self.connection_worker
            and self.connection_worker.isRunning()
        ):
            return

        url = self.api_input.text().strip()

        if not url:
            return

        self.test_button.setEnabled(False)

        self.status.setText("● Testing...")
        self.status.setStyleSheet("color: #facc15;")

        self.connection_worker = ConnectionWorker(url)

        self.connection_worker.success.connect(
            self.on_connection_success
        )
        self.connection_worker.error.connect(
            self.on_connection_error
        )
        self.connection_worker.finished.connect(
            self.on_connection_finished
        )

        self.connection_worker.start()

    def on_connection_success(self):

        self.status.setText("● Connected")
        self.status.setStyleSheet("color: #4ade80;")

    def on_connection_error(self, message):

        self.status.setText("● Disconnected")
        self.status.setStyleSheet("color: #f87171;")

        QMessageBox.warning(
            self,
            "Connection Failed",
            message,
        )

    def on_connection_finished(self):

        self.test_button.setEnabled(True)
        self.connection_worker = None


# ==================================================
# نقطهٔ شروع برنامه
# ==================================================

if __name__ == "__main__":

    app = QApplication(sys.argv)

    font = QFont("AradVF")
    font.setPointSize(10)
    app.setFont(font)

    window = ChatWindow()
    window.show()

    sys.exit(app.exec())
