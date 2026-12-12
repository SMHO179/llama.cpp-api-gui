"""تجزیه و اجرای دستورات اسلش.

Dispatcher فقط نام دستور و آرگومانها را جدا میکند و Handler ثبتشده در Registry
را فرا میخواند. هیچ فرمان سیستمعاملی اجرا نمیشود: تنها Handlerهایی که صریحاً
ثبت شدهاند اجازهٔ اجرا دارند. به همین دلیل این ماژول هیچ وابستگی به Qt ندارد.
"""

import shlex


class CommandDispatcher:
    """پل میان ورودی کاربر و Handlerهای دستورات."""

    def __init__(self, registry, output_callback):
        self.registry = registry
        self.output_callback = output_callback

    @staticmethod
    def parse(raw_command: str) -> tuple[str, list[str]]:
        """ورودی را به «نام دستور» و «لیست آرگومانها» تقسیم میکند.

        ``escape`` را خاموش میکنیم تا backslash مسیرهای ویندوزی مانند
        ``C:\\My Folder\\a.txt`` دستنخورده بماند، ولی نقلقولها همچنان
        گروهبندی شوند. نقلقول بازمانده توسط shlex خطا میدهد و در ``execute``
        به پیامی قابل فهم تبدیل میشود.
        """

        lexer = shlex.shlex(raw_command, posix=True)
        lexer.whitespace_split = True
        lexer.escape = ""
        lexer.commenters = ""
        parts = list(lexer)

        if not parts:
            raise ValueError("دستور خالی است.")

        return parts[0], parts[1:]

    def execute(self, raw_command: str) -> None:
        """دستور را تجزیه، اعتبارسنجی و سپس اجرا میکند.

        خطاها بیصدا نادیده گرفته نمیشوند: هر خطا از طریق ``output_callback``
        به رابط میرسد تا کاربر علت را ببیند.
        """

        try:
            name, arguments = self.parse(raw_command)
        except ValueError as error:
            self.output_callback(f"خطای تجزیه دستور: {error}")
            return

        if not name.startswith("/"):
            self.output_callback("دستور باید با / شروع شود.")
            return

        command = self.registry.get(name)
        if command is None:
            self.output_callback(
                f"دستور ناشناخته: `{name}`\n"
                "برای مشاهده دستورات از /help استفاده کنید."
            )
            return

        try:
            command.handler(arguments)
        except (TypeError, ValueError) as error:
            # آرگومان بد توسط Handler تشخیص داده شد؛ پیام آن مستقیم به کاربر میرسد.
            self.output_callback(f"آرگومان نامعتبر برای {name}: {error}")
        except Exception as error:
            # خطای غیرمنتظره نباید موجب بسته شدن رابط شود.
            self.output_callback(f"خطا در اجرای {name}: {error}")
