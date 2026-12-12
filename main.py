
import sys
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


API_URL = "http://127.0.0.1:8080/v1/chat/completions"
MODEL = "local-model"


class ChatWorker(QThread):
    finished_response = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self, messages):
        super().__init__()
        self.messages = messages

    def run(self):
        try:
            response = requests.post(
                API_URL,
                json={
                    "model": MODEL,
                    "messages": self.messages,
                    "temperature": 0.7,
                    "max_tokens": 2048,
                    "stream": False,
                },
                timeout=300,
            )

            response.raise_for_status()
            data = response.json()

            answer = data["choices"][0]["message"]["content"]
            self.finished_response.emit(answer)

        except requests.RequestException as e:
            self.error.emit(f"Connection error:\n{e}")

        except (KeyError, IndexError, ValueError) as e:
            self.error.emit(f"Invalid API response:\n{e}")


class ChatWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("llama.cpp-api-gui")
        self.resize(900, 700)

        self.messages = [
            {
                "role": "system",
                "content": "You are a helpful AI assistant.",
            }
        ]

        self.worker = None
        self.init_ui()

    def init_ui(self):

        central = QWidget()
        self.setCentralWidget(central)

        layout = QVBoxLayout(central)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # Header
        header = QHBoxLayout()

        title = QLabel("Void AI")
        title.setStyleSheet(
            "font-size: 24px; font-weight: bold;"
        )

        self.status = QLabel("● Disconnected")
        self.status.setStyleSheet("color: #f87171;")

        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.status)

        layout.addLayout(header)

        # API settings
        settings = QHBoxLayout()

        self.api_input = QLineEdit(API_URL)
        self.api_input.setPlaceholderText("API URL")

        self.model_input = QLineEdit(MODEL)
        self.model_input.setPlaceholderText("Model name")

        self.test_button = QPushButton("Test")
        self.test_button.clicked.connect(self.test_connection)

        settings.addWidget(self.api_input, 3)
        settings.addWidget(self.model_input, 1)
        settings.addWidget(self.test_button)

        layout.addLayout(settings)

        # Chat history
        self.chat = QTextEdit()
        self.chat.setReadOnly(True)
        self.chat.setPlaceholderText("Conversation starts here...")

        layout.addWidget(self.chat, 1)

        # Input
        input_layout = QHBoxLayout()

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("پیامت را بنویس...")
        self.input.setMaximumHeight(100)

        self.send_button = QPushButton("Send")
        self.send_button.setMinimumWidth(100)
        self.send_button.clicked.connect(self.send_message)

        input_layout.addWidget(self.input, 1)
        input_layout.addWidget(self.send_button)

        layout.addLayout(input_layout)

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

    def append_message(self, role, content):

        if role == "user":
            color = "#60a5fa"
            name = "You"
        else:
            color = "#4ade80"
            name = "Assistant"

        self.chat.append(
            f'<p style="color:{color}; font-weight:bold;">'
            f'{name}</p>'
            f'<p style="white-space:pre-wrap;">'
            f'{content}</p>'
            '<hr style="border:1px solid #3f3f46;">'
        )

    def send_message(self):

        text = self.input.toPlainText().strip()

        if not text:
            return

        if self.worker and self.worker.isRunning():
            return

        self.messages.append({
            "role": "user",
            "content": text,
        })

        self.append_message("user", text)
        self.input.clear()

        self.api_url = self.api_input.text().strip()
        self.model = self.model_input.text().strip()

        # Use the current settings
        global API_URL, MODEL
        API_URL = self.api_url
        MODEL = self.model

        self.send_button.setEnabled(False)
        self.status.setText("● Thinking...")
        self.status.setStyleSheet("color: #facc15;")

        self.worker = ChatWorker(self.messages.copy())
        self.worker.finished_response.connect(self.on_response)
        self.worker.error.connect(self.on_error)
        self.worker.finished.connect(self.on_finished)
        self.worker.start()

    def on_response(self, answer):

        self.messages.append({
            "role": "assistant",
            "content": answer,
        })

        self.append_message("assistant", answer)

    def on_error(self, message):

        QMessageBox.warning(
            self,
            "API Error",
            message,
        )

        self.status.setText("● Error")
        self.status.setStyleSheet("color: #f87171;")

    def on_finished(self):

        self.send_button.setEnabled(True)

        if self.status.text() != "● Error":
            self.status.setText("● Connected")
            self.status.setStyleSheet("color: #4ade80;")

    def test_connection(self):

        url = self.api_input.text().strip()

        try:
            response = requests.get(
                url.rsplit("/", 2)[0] + "/models",
                timeout=5,
            )
            response.raise_for_status()

            self.status.setText("● Connected")
            self.status.setStyleSheet("color: #4ade80;")

        except requests.RequestException as e:
            QMessageBox.warning(
                self,
                "Connection Failed",
                str(e),
            )


if __name__ == "__main__":

    app = QApplication(sys.argv)

    # Application font
    font = QFont("AradVF")
    font.setPointSize(10)
    app.setFont(font)

    window = ChatWindow()
    window.show()

    sys.exit(app.exec())
