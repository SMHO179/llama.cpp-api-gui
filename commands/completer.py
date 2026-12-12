"""ورودی چت با تکمیل خودکار دستورات.

تکمیل به سبک Fish عمل میکند: با نوشتن ``/`` فهرست دستورات ظاهر میشود،
با ادامهٔ تایپ فیلتر میشود و با Tab یا Right انتخاب میگردد.
منطق تکمیل در متدهای جداگانه (prefix،suggestions،apply) قرار دارد تا بعداً
بتوان پیشنهاد درونخطی، آرگومانها و تاریخچه دستورات را بدون تغییر ساختار اضافه کرد.
"""

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QPlainTextEdit,
    QListWidget,
    QListWidgetItem,
)

from syntax_highlight import CodeHighlighter, detect_language


class CommandInput(QPlainTextEdit):
    """ورودی چندخطی چت که دستورات اسلش را نیز تشخیص میدهد.

    کلیدها:
        Tab / Right : پذیرفتن پیشنهاد انتخابشده
        Up / Down   : حرکت میان پیشنهادها
        Enter       : اجرای دستور اسلش
        Ctrl+Enter  : ارسال پیام عادی
    """

    command_submitted = pyqtSignal(str)
    message_submitted = pyqtSignal(str)

    def __init__(self, registry, parent=None):
        super().__init__(parent)

        self.registry = registry

        # فهرست پیشنهادها را نگه میداریم تا مرحلهٔ بعدی (پیشنهاد درونخطی)
        # نیازی به محاسبهٔ مجدد آنها نداشته باشد.
        self.suggestions = []

        # پاپآپ بهعنوان پنجرهٔ جدا نمایش داده میشود تا از قاب ورودی بیرون بزند.
        self.popup = QListWidget()
        self.popup.setWindowFlags(Qt.WindowType.Popup)
        self.popup.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.popup.setMaximumHeight(220)
        self.popup.setMinimumWidth(280)
        self.popup.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.popup.setStyleSheet("""
            QListWidget {
                background-color: #27272a;
                color: #e4e4e7;
                border: 1px solid #52525b;
                border-radius: 8px;
                padding: 5px;
                outline: none;
            }

            QListWidget::item {
                padding: 9px;
                border-radius: 5px;
            }

            QListWidget::item:selected {
                background-color: #3f3f46;
                color: white;
            }
        """)

        # متن راستچین، هماهنگ با بقیهٔ رابط و متن فارسی کاربر.
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        # تنها به متنی که شبیه کد است رنگبندی اعمال میشود؛
        # رنگبندی هنگام تایپ دستورها فعال نمیشود.
        self.highlighter = CodeHighlighter(self.document())

        # rehighlight نباید در میان پردازش سیگنال textChanged فراخوانده شود،
        # چون سند در حال تغییر است؛ بنابراین با یک تایمر صفرثانیهای به
        # بعد از اتمام تغییر، موکول میگردد.
        self._highlight_timer = QTimer(self)
        self._highlight_timer.setSingleShot(True)
        self._highlight_timer.setInterval(0)
        self._highlight_timer.timeout.connect(self.apply_highlighting)
        self._forced_language = None

        # هر تغییر متن، هم پیشنهادها و هم رنگبندی را تازه میکند.
        self.textChanged.connect(self.update_suggestions)
        self.textChanged.connect(self.update_highlighting)

    # --------------------------------------------------
    # تشخیص پیشوند
    # --------------------------------------------------

    def get_command_prefix(self):
        """پیشوند دستور را در صورت امکان برمیگرداند وگرنه ``None``.

        دستورها فقط در خط اول پذیرفته میشوند و پس از شروع آرگومانها،
        پیشنهادها پنهان میشوند تا فیلتر کردن آرگومانها با فیلتر دستورات
        اشتباه نشود.
        """

        text = self.toPlainText()

        if "\n" in text:
            return None

        text = text.strip()

        if not text.startswith("/") or any(char.isspace() for char in text):
            return None

        return text

    # --------------------------------------------------
    # پیشنهادها
    # --------------------------------------------------

    def update_suggestions(self):
        """فهرست پیشنهادها را بر اساس متن فعلی میسازد و نمایش میدهد."""

        prefix = self.get_command_prefix()

        if prefix is None:
            self.hide_popup()
            return

        # جستوجو در Registry انجام میشود تا تکمیل از فهرست دستورات ثبتشده
        # پیروی کند و نیازی به نگهداری لیست موازی نباشد.
        self.suggestions = self.registry.search(prefix)

        self.popup.clear()

        if not self.suggestions:
            self.hide_popup()
            return

        for command in self.suggestions:
            item = QListWidgetItem(
                f"{command.name}   —   {command.description}"
            )

            # نام واقعی دستور ذخیره میشود چون متن آیتم شامل توضیح هم هست.
            item.setData(Qt.ItemDataRole.UserRole, command.name)
            self.popup.addItem(item)

        self.popup.setCurrentRow(0)
        self.show_popup()

    def show_popup(self):
        """پاپآپ را درست زیر محل فعلی مکاننما قرار میدهد."""

        if self.popup.count() == 0:
            return

        cursor_rect = self.cursorRect()
        global_position = self.mapToGlobal(cursor_rect.bottomLeft())

        self.popup.move(global_position)
        self.popup.resize(
            max(self.width(), 320),
            min(self.popup.count() * 42 + 12, 220),
        )
        self.popup.show()

    def hide_popup(self):
        """پیشنهادها را پنهان میکند و کش آنها را هم پاک می نماید."""

        self.suggestions = []
        self.popup.hide()

    # --------------------------------------------------
    # رنگبندی متن
    # --------------------------------------------------

    def update_highlighting(self):
        """درخواست رنگبندی را برای بعد از اتمام تغییر متن زمانبندی میکند."""

        self._highlight_timer.start()

    def set_code_language(self, language):
        """زبان را صریحاً تعیین میکند (مثلاً بر اساس پسوند فایل /read)."""

        self._forced_language = language
        self._highlight_timer.start()

    def apply_highlighting(self):
        """قواعد رنگبندی را با زبان مشخصشده یا حدسزده بروزرسانی میکند."""

        language = self._forced_language

        if language is None:
            language = detect_language(self.toPlainText())

        self._forced_language = None
        self.highlighter.set_language(language)

    def selected_command_name(self):
        """نام دستور انتخابشده در فهرست پیشنهادها را میدهد."""

        item = self.popup.currentItem()

        if item is None:
            return None

        return item.data(Qt.ItemDataRole.UserRole)

    # --------------------------------------------------
    # پذیرفتن پیشنهاد
    # --------------------------------------------------

    def complete_command(self):
        """پیشنهاد انتخابشده را در ورودی قرار میدهد.

        یک فاصلهٔ انتهایی اضافه میشود تا کاربر مستقیم آرگومانها را بنویسد؛
        وجود فاصله سبب میشود پیشنهادها در همان لحظه پنهان شوند.
        """

        command_name = self.selected_command_name()

        if command_name is None:
            return

        self.setPlainText(command_name + " ")
        self.setFocus()

        cursor = self.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.setTextCursor(cursor)

        self.popup.hide()

    # --------------------------------------------------
    # رویدادهای صفحهکلید
    # --------------------------------------------------

    def keyPressEvent(self, event):
        """مدیریت کلیدهای تکمیل، اجرا و ارسال پیام."""

        key = event.key()

        if self.popup.isVisible():
            if key == Qt.Key.Key_Down:
                self.popup.setCurrentRow(
                    min(self.popup.currentRow() + 1, self.popup.count() - 1)
                )
                return

            if key == Qt.Key.Key_Up:
                self.popup.setCurrentRow(max(self.popup.currentRow() - 1, 0))
                return

            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Right):
                self.complete_command()
                return

            if key == Qt.Key.Key_Escape:
                self.popup.hide()
                return

        # Ctrl+Enter پیام عادی را میفرستد حتی اگر متن با / شروع شده باشد.
        if (
            key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            text = self.toPlainText().strip()

            if text:
                self.clear()
                self.message_submitted.emit(text)
            return

        # Enter برای دستور اسلش، آن را به Dispatcher میسپارد.
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            text = self.toPlainText().strip()

            if text.startswith("/"):
                self.clear()
                self.popup.hide()
                self.command_submitted.emit(text)
                return

        # Enter معمولی یا سایر کلیدها توسط QPlainTextEdit مدیریت میشوند
        # تا نوشتن پیامهای چندخطی حفظ شود.
        super().keyPressEvent(event)
