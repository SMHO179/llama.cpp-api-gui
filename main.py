
import sys
import html
import requests

from PyQt6.QtCore import QThread, pyqtSignal, Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTextEdit,
    QPlainTextEdit,
    QPushButton,
    QLabel,
    QLineEdit,
    QMessageBox,
)


# --------------------------------------------------
# Default API Configuration
# --------------------------------------------------

API_URL = "http://127.0.0.1:8080/v1/chat/completions"
MODEL = "local-model"

SYSTEM_PROMPT = "You are a helpful AI assistant."


# --------------------------------------------------
# Chat Worker
# Handles API requests in a separate thread
# --------------------------------------------------

class ChatWorker(QThread):

    # Signals used to communicate with the main UI thread
    finished_response = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, api_url, model, messages):
        super().__init__()

        # Store request configuration locally.
        # Avoid using global variables.
        self.api_url = api_url
        self.model = model
        self.messages = messages

    def run(self):
        """
        Send a chat completion request to llama.cpp.

        This method runs inside a separate thread,
        so the main GUI remains responsive.
        """

        try:
            response = requests.post(
                self.api_url,
                json={
                    "model": self.model,
                    "messages": self.messages,
                    "temperature": 0.7,
                    "max_tokens": 2048,
                    "stream": False,
                },
                timeout=(10, 300),
            )

            # Raise an exception for HTTP errors
            response.raise_for_status()

            # Parse the JSON response
            data = response.json()

            # Validate the response structure
            choices = data.get("choices")

            if not isinstance(choices, list) or not choices:
                raise ValueError("No choices found in API response.")

            message = choices[0].get("message", {})

            answer = message.get("content")

            if not isinstance(answer, str):
                raise ValueError("Invalid or missing message content.")

            self.finished_response.emit(answer)

        except requests.Timeout:
            self.error.emit(
                "Request timed out.\n"
                "The model may be taking too long to respond."
            )

        except requests.ConnectionError:
            self.error.emit(
                "Cannot connect to llama.cpp server.\n"
                "Make sure the server is running."
            )

        except requests.HTTPError as e:
            self.error.emit(
                f"HTTP Error:\n{e}\n\n"
                f"Server response:\n{e.response.text[:1000]}"
            )

        except requests.RequestException as e:
            self.error.emit(f"Request Error:\n{e}")

        except (ValueError, KeyError, TypeError) as e:
            self.error.emit(f"Invalid API response:\n{e}")


# --------------------------------------------------
# Connection Test Worker
# Tests the API without blocking the GUI
# --------------------------------------------------

class ConnectionWorker(QThread):

    success = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(self, api_url):
        super().__init__()
        self.api_url = api_url

    def run(self):

        try:
            # Convert chat completion URL to models endpoint.
            # Example:
            # /v1/chat/completions -> /v1/models

            base_url = self.api_url.rsplit("/", 2)[0]
            models_url = base_url + "/models"

            response = requests.get(
                models_url,
                timeout=5,
            )

            response.raise_for_status()

            self.success.emit()

        except requests.RequestException as e:
            self.error.emit(str(e))


# --------------------------------------------------
# Main Application Window
# --------------------------------------------------

class ChatWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("llama.cpp-api-gui")
        self.resize(900, 700)

        # Conversation history
        self.messages = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            }
        ]

        # Keep references to active workers.
        # This prevents workers from being destroyed prematurely.
        self.worker = None
        self.connection_worker = None

        # Track the pending user message.
        self.pending_message = None

        self.init_ui()

    # --------------------------------------------------
    # UI Initialization
    # --------------------------------------------------

    def init_ui(self):

        central = QWidget()
        self.setCentralWidget(central)

        layout = QVBoxLayout(central)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # ---------------- Header ----------------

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

        # ---------------- API Settings ----------------

        settings = QHBoxLayout()

        self.api_input = QLineEdit(API_URL)
        self.api_input.setPlaceholderText("API URL")

        self.model_input = QLineEdit(MODEL)
        self.model_input.setPlaceholderText("Model name")

        self.test_button = QPushButton("Test")
        self.test_button.clicked.connect(
            self.test_connection
        )

        settings.addWidget(self.api_input, 3)
        settings.addWidget(self.model_input, 1)
        settings.addWidget(self.test_button)

        layout.addLayout(settings)

        # ---------------- Chat History ----------------

        self.chat = QTextEdit()
        self.chat.setReadOnly(True)
        self.chat.setPlaceholderText(
            "Conversation starts here..."
        )

        layout.addWidget(self.chat, 1)

        # ---------------- Message Input ----------------

        input_layout = QHBoxLayout()

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText(
            "پیامت را بنویس..."
        )
        self.input.setMaximumHeight(100)

        self.send_button = QPushButton("Send")
        self.send_button.setMinimumWidth(100)

        self.send_button.clicked.connect(
            self.send_message
        )

        input_layout.addWidget(self.send_button)
        input_layout.addWidget(self.input)

        layout.addLayout(input_layout)

        # ---------------- Application Style ----------------

        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #18181b;
                color: #e4e4e7;
            }

            QTextEdit, QPlainTextEdit, QLineEdit {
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

        # Set RTL direction for text input
        self.input.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

    # --------------------------------------------------
    # Chat Message Rendering
    # --------------------------------------------------

    def append_message(self, role, content):
        """
        Display a message in the chat history.

        html.escape() prevents user/model text from
        being interpreted as HTML markup.
        """

        if role == "user":
            color = "#60a5fa"
            name = "You"

        else:
            color = "#4ade80"
            name = "Assistant"

        # Escape HTML-sensitive characters
        safe_content = html.escape(content)

        # Preserve line breaks and whitespace
        self.chat.append(
            f'<p style="color:{color}; font-weight:bold;">'
            f'{name}</p>'
            f'<p style="white-space:pre-wrap;">'
            f'{safe_content}</p>'
            '<hr style="border:1px solid #3f3f46;">'
        )

    # --------------------------------------------------
    # Send Message
    # --------------------------------------------------

    def send_message(self):

        text = self.input.toPlainText().strip()

        # Ignore empty messages
        if not text:
            return

        # Prevent multiple simultaneous requests
        if self.worker and self.worker.isRunning():
            return

        api_url = self.api_input.text().strip()
        model = self.model_input.text().strip()

        # Validate configuration
        if not api_url or not model:
            QMessageBox.warning(
                self,
                "Invalid Settings",
                "API URL and model name are required.",
            )
            return

        # Keep a copy of the message.
        # It will be committed to history only after success.
        self.pending_message = {
            "role": "user",
            "content": text,
        }

        # Display the user message
        self.append_message("user", text)

        # Clear input
        self.input.clear()

        # Disable controls during generation
        self.send_button.setEnabled(False)
        self.test_button.setEnabled(False)

        self.status.setText("● Thinking...")
        self.status.setStyleSheet(
            "color: #facc15;"
        )

        # Create worker with current settings
        request_messages = (
            self.messages + [self.pending_message]
        )

        self.worker = ChatWorker(
            api_url,
            model,
            request_messages,
        )

        # Connect worker signals
        self.worker.finished_response.connect(
            self.on_response
        )

        self.worker.error.connect(
            self.on_error
        )

        self.worker.finished.connect(
            self.on_finished
        )

        # Start background execution
        self.worker.start()

    # --------------------------------------------------
    # Successful API Response
    # --------------------------------------------------

    def on_response(self, answer):

        # Commit user message only after successful response
        self.messages.append(self.pending_message)

        # Save assistant response
        self.messages.append({
            "role": "assistant",
            "content": answer,
        })

        # Display response
        self.append_message("assistant", answer)

        self.pending_message = None

    # --------------------------------------------------
    # API Error Handler
    # --------------------------------------------------

    def on_error(self, message):

        QMessageBox.warning(
            self,
            "API Error",
            message,
        )

        # Restore failed message to input
        if self.pending_message:
            self.input.setPlainText(
                self.pending_message["content"]
            )

        self.pending_message = None

        self.status.setText("● Error")
        self.status.setStyleSheet(
            "color: #f87171;"
        )

    # --------------------------------------------------
    # Worker Finished
    # --------------------------------------------------

    def on_finished(self):

        self.send_button.setEnabled(True)
        self.test_button.setEnabled(True)

        # Update status only if no error occurred
        if self.status.text() != "● Error":

            self.status.setText("● Connected")
            self.status.setStyleSheet(
                "color: #4ade80;"
            )

        # Release worker reference after completion
        self.worker = None

    # --------------------------------------------------
    # Test API Connection
    # --------------------------------------------------

    def test_connection(self):

        if self.connection_worker and self.connection_worker.isRunning():
            return

        url = self.api_input.text().strip()

        if not url:
            QMessageBox.warning(
                self,
                "Invalid URL",
                "Please enter an API URL.",
            )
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


# --------------------------------------------------
# Application Entry Point
# --------------------------------------------------

if __name__ == "__main__":

    app = QApplication(sys.argv)

    # Application font
    font = QFont("AradVF")
    font.setPointSize(10)

    app.setFont(font)

    # Create and display main window
    window = ChatWindow()
    window.show()

    # Start Qt event loop
    sys.exit(app.exec())
