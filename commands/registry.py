"""ثبت و جستوجوی دستورات.

این ماژول هیچ دستوری اجرا نمیکند؛ فقط مجموعهای از دستورات را نگه میدارد.
جدا کردن «نگهداری» از «اجرا» باعث میشود Handlerها بتوانند آزادانه تغییر کنند
 بدون اینکه منطق جستوجو یا تکمیل دستورات تحت تأثیر قرار بگیرد.
"""

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Command:
    """مشخصات یک دستور اسلش.

    ``frozen`` بودن یعنی پس از ثبت، مشخصات دستور بهطور تصادفی تغییر نکند.
    Handler لیستی از آرگومانها میگیرد و مسئول اجرای دستور است.
    """

    name: str
    description: str
    usage: str
    handler: Callable[[list[str]], None]


class CommandRegistry:
    """مخزن درونحافظهای دستورات.

    از دیکشنری استفاده میشود چون هم یافتن دستور بر اساس نام و هم جستوجوی
    پیشوندی، بدون پیمایش دستورات اضافی انجام میشود.
    """

    def __init__(self):
        self._commands: dict[str, Command] = {}

    def register(self, command: Command) -> None:
        """دستور را ثبت میکند یا دستور همنام را جایگزین مینماید.

        جایگزینی عمداً مجاز است تا راهاندازی مجدد رابط، خطای «دستور تکراری»
        ایجاد نکند. اعتبارسنجی نام از جلو میگیرد که عبارتی مانند «clear هد»
        بهعنوان دستور ثبت شود و تجزیهٔ ورودی را مختل نماید.
        """

        name = command.name
        if not name.startswith("/") or any(character.isspace() for character in name):
            raise ValueError(f"Invalid command name: {name!r}")
        if not callable(command.handler):
            raise TypeError(f"Handler for {name!r} is not callable")

        self._commands[name] = command

    def unregister(self, name: str) -> bool:
        """دستور را حذف میکند؛ مشخص میکند آیا چیزی حذف شده است یا خیر."""

        return self._commands.pop(name, None) is not None

    def get(self, name: str) -> Command | None:
        """دستور با نام دقیق را مییابد یا ``None`` برمیگرداند."""

        return self._commands.get(name)

    def all(self) -> list[Command]:
        """همه دستورات را بر اساس نام مرتب شده برمیگرداند.

        مرتب بودن، فهرست ``/help`` و پیشنهادها را قابل پیشبینی میکند.
        """

        return sorted(self._commands.values(), key=lambda command: command.name)

    def names(self) -> list[str]:
        """نام همه دستورات ثبتشده را برمیگرداند."""

        return [command.name for command in self.all()]

    def search(self, prefix: str) -> list[Command]:
        """دستوراتی را که با پیشوند دادهشده شروع میشوند، پیدا میکند.

        جستوجو به بزرگی و کوچکی حروف حساس نیست تا ``/MO`` نیز ``/model``
        و ``/models`` را پیشنهاد دهد.
        """

        needle = prefix.lower()
        return [
            command
            for command in self.all()
            if command.name.lower().startswith(needle)
        ]
