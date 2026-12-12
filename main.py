
import sys
import html
import requests
import markdown
import bleach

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
)


# ==================================================
# APPLICATION CONFIGURATION
# ==================================================

API_URL = "http://127.0.0.1:8080/v1/chat/completions"
MODEL = "local-model"

SYSTEM_PROMPT = """
You are a helpful AI assistant.
Answer in the language used by the user.
Use Markdown formatting when appropriate.
For code, always use fenced code blocks.
"""

# Generation parameters
GENERATION_CONFIG = {
    "temperature": 0.7,
    "top_p": 0.9,
    "top_k": 40,
    "min_p": 0.05,
    "repeat_penalty": 1.1,
    "max_tokens": 1024,
}

# Approximate context budget.
# This is NOT the actual llama.cpp context size.
CONTEXT_BUDGET = 8192

# Reserve tokens for the model response.
RESPONSE_RESERVE = GENERATION_CONFIG["max_tokens"]


# ==================================================
# MARKDOWN ENGINE
# ==================================================

# Allowed HTML tags after Markdown conversion.
# This prevents arbitrary HTML from being displayed.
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
    """
    Convert Markdown into safe HTML.

    Supports:
    - Headings
    - Bold and italic text
    - Lists
    - Tables
    - Blockquotes
    - Fenced code blocks
    - Links
    """

    # Convert Markdown to HTML.
    converted = markdown.markdown(
        content,
        extensions=[
            "fenced_code",
            "tables",
            "sane_lists",
        ],
    )

    # Remove potentially unsafe HTML.
    safe_html = bleach.clean(
        converted,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        protocols={"http", "https", "mailto"},
        strip=True,
    )

    # Add target-independent styling through CSS.
    return safe_html


# ==================================================
# CONTEXT MANAGER
# ==================================================

def estimate_tokens(text):
    """
    Rough token estimation.

    This is only an approximation.
    Actual token counts depend on the model tokenizer.
    """

    return max(1, len(text) // 4)


def trim_messages(messages):
    """
    Reduce conversation history when it exceeds
    the configured approximate context budget.

    The system prompt is always preserved.

    Old user/assistant message pairs are removed first.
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

        # Preserve the system prompt.
        if len(result) <= 3:
            break

        # Remove the oldest user/assistant pair.
        if (
            result[1]["role"] == "user"
            and result[2]["role"] == "assistant"
        ):
            del result[1:3]
        else:
            del result[1]

    return result


# ==================================================
# CHAT WORKER
# ==================================================

class ChatWorker(QThread):

    finished_response = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, api_url, model, messages):
        super().__init__()

        self.api_url = api_url
        self.model = model
        self.messages = messages

    def run(self):

        try:
            # Create an isolated HTTP session.
            with requests.Session() as session:

                payload = {
                    "model": self.model,
                    "messages": self.messages,
                    **GENERATION_CONFIG,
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
                raise ValueError(
                    "The API returned no choices."
                )

            message = choices[0].get("message", {})
            answer = message.get("content")

            if not isinstance(answer, str):
                raise ValueError(
                    "Invalid response content."
                )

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
# CONNECTION WORKER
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

            # Convert /v1/chat/completions into /v1/models.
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
# MAIN WINDOW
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

        self.worker = None
        self.connection_worker = None

        self.pending_message = None

        # Store rendered messages separately.
        self.chat_entries = []

        self.init_ui()

    # --------------------------------------------------
    # UI
    # --------------------------------------------------

    def init_ui(self):

        central = QWidget()
        self.setCentralWidget(central)

        layout = QVBoxLayout(central)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # Header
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

        # API settings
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

        # Chat history
        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)
        self.chat.setOpenLinks(True)
        self.chat.setReadOnly(True)

        self.chat.setPlaceholderText(
            "Conversation starts here..."
        )

        layout.addWidget(self.chat, 1)

        # Input
        input_layout = QHBoxLayout()

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText(
            "پیامت را بنویس..."
        )
        self.input.setMaximumHeight(110)
        self.input.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft
        )

        self.send_button = QPushButton("Send")
        self.send_button.setMinimumWidth(100)

        self.send_button.clicked.connect(
            self.send_message
        )

        input_layout.addWidget(self.send_button)
        input_layout.addWidget(self.input)

        layout.addLayout(input_layout)

        # Styling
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

        # Markdown document styling.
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
    # Markdown Message Rendering
    # --------------------------------------------------

    def append_message(self, role, content):

        if role == "user":
            name = "You"
            color = "#60a5fa"

        else:
            name = "Assistant"
            color = "#4ade80"

        # Convert Markdown to safe HTML.
        rendered_content = render_markdown(content)

        # Escape the message title separately.
        safe_name = html.escape(name)

        # Save the message for rebuilding the document.
        self.chat_entries.append(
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

        # Rebuild the document.
        # This is simple and suitable for small conversations.
        self.chat.setHtml(
            "<html><body>"
            + "".join(self.chat_entries)
            + "</body></html>"
        )

        # Scroll to the latest message.
        scrollbar = self.chat.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    # --------------------------------------------------
    # Send Message
    # --------------------------------------------------

    def send_message(self):

        text = self.input.toPlainText().strip()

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

        # Show user message immediately.
        self.append_message("user", text)

        self.input.clear()

        # Build a temporary request history.
        # The permanent history changes only after success.
        request_messages = (
            self.messages + [self.pending_message]
        )

        # Optimize context size.
        request_messages = trim_messages(
            request_messages
        )

        self.send_button.setEnabled(False)
        self.test_button.setEnabled(False)

        self.status.setText("● Thinking...")
        self.status.setStyleSheet(
            "color: #facc15;"
        )

        self.worker = ChatWorker(
            api_url,
            model,
            request_messages,
        )

        self.worker.finished_response.connect(
            self.on_response
        )

        self.worker.error.connect(
            self.on_error
        )

        self.worker.finished.connect(
            self.on_finished
        )

        self.worker.start()

    # --------------------------------------------------
    # Successful Response
    # --------------------------------------------------

    def on_response(self, answer):

        # Store the user message.
        self.messages.append(
            self.pending_message
        )

        # Store the assistant response.
        self.messages.append({
            "role": "assistant",
            "content": answer,
        })

        # Display Markdown response.
        self.append_message(
            "assistant",
            answer,
        )

        self.pending_message = None

    # --------------------------------------------------
    # Error Handling
    # --------------------------------------------------

    def on_error(self, message):

        QMessageBox.warning(
            self,
            "API Error",
            message,
        )

        # Restore the failed message.
        if self.pending_message:
            self.input.setPlainText(
                self.pending_message["content"]
            )

        # Remove the failed message from visual history.
        if self.chat_entries:
            self.chat_entries.pop()

            self.chat.setHtml(
                "<html><body>"
                + "".join(self.chat_entries)
                + "</body></html>"
            )

        self.pending_message = None

        self.status.setText("● Error")
        self.status.setStyleSheet(
            "color: #f87171;"
        )

    # --------------------------------------------------
    # Worker Completion
    # --------------------------------------------------

    def on_finished(self):

        self.send_button.setEnabled(True)
        self.test_button.setEnabled(True)

        if self.status.text() != "● Error":

            self.status.setText("● Connected")
            self.status.setStyleSheet(
                "color: #4ade80;"
            )

        self.worker = None

    # --------------------------------------------------
    # Connection Test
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
        self.status.setStyleSheet(
            "color: #facc15;"
        )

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
        self.status.setStyleSheet(
            "color: #4ade80;"
        )

    def on_connection_error(self, message):

        self.status.setText("● Disconnected")
        self.status.setStyleSheet(
            "color: #f87171;"
        )

        QMessageBox.warning(
            self,
            "Connection Failed",
            message,
        )

    def on_connection_finished(self):

        self.test_button.setEnabled(True)
        self.connection_worker = None


# ==================================================
# APPLICATION ENTRY POINT
# ==================================================

if __name__ == "__main__":

    app = QApplication(sys.argv)

    # Application font
    font = QFont("AradVF")
    font.setPointSize(10)

    app.setFont(font)

    # Create main window
    window = ChatWindow()
    window.show()

    # Start Qt event loop
    sys.exit(app.exec())
