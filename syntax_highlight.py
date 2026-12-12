"""رنگبندی سبک زبانهای برنامهنویسی، بدون وابستگی خارجی.

هم تبدیل بلوکهای کد Markdown به HTML رنگی و هم هایلایت ورودی چت،
از یک مجموعه الگو استفاده میکنند تا رفتار دو محل یکسان بماند.
الگوها سادهاند عمداً: پوشش کامل تمام زبانها وظیفهٔ کتابخانهای خارجی است،
اما زبانهای رایج را بدون اضافه کردن وابستگی پوشش میدهند.
"""

import html
import re

from PyQt6.QtCore import QRegularExpression
from PyQt6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat


COLORS = {
    "keyword": "#c678dd",
    "string": "#98c379",
    "comment": "#7f848e",
    "number": "#d19a66",
    "function": "#61afef",
    "builtin": "#e5c07b",
    "tag": "#f07178",
    "attribute": "#56b6c2",
}


def keyword_pattern(words):
    """الگوی تطابق کلمات کلیدی را میسازد."""

    return r"\b(?:" + "|".join(words) + r")\b"


STRING_RULE = (
    "string",
    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
)
NUMBER_RULE = ("number", r"\b\d+(?:\.\d+)?\b")
FUNCTION_RULE = ("function", r"\b[A-Za-z_]\w*(?=\s*\()")

PYTHON = [
    ("comment", r"#.*$"),
    (
        "string",
        r'(?:[rbfu]{0,2})?(?:"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|'
        r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')',
    ),
    ("builtin", keyword_pattern([
        "self", "None", "True", "False", "print", "len", "range",
        "str", "int", "float", "list", "dict", "set", "tuple",
    ])),
    ("keyword", keyword_pattern([
        "def", "class", "return", "if", "elif", "else", "for", "while",
        "in", "not", "and", "or", "is", "import", "from", "as",
        "with", "try", "except", "finally", "raise", "yield", "lambda",
        "async", "await", "pass", "break", "continue", "global",
    ])),
    NUMBER_RULE,
    FUNCTION_RULE,
]

JAVASCRIPT = [
    ("comment", r"//.*$|/\*.*\*/"),
    (
        "string",
        r'`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
    ),
    ("builtin", keyword_pattern([
        "true", "false", "null", "undefined", "console", "Math",
        "JSON", "Promise", "Array", "Object", "String", "Number",
    ])),
    ("keyword", keyword_pattern([
        "function", "const", "let", "var", "if", "else", "for", "while",
        "return", "class", "extends", "new", "this", "async", "await",
        "import", "export", "from", "default", "try", "catch", "throw",
        "typeof", "instanceof", "switch", "case", "break", "continue",
        "interface", "type", "enum", "implements", "public", "private",
    ])),
    NUMBER_RULE,
    FUNCTION_RULE,
]

GO = [
    ("comment", r"//.*$|/\*.*\*/"),
    ("string", r'`[^`]*`|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''),
    ("builtin", keyword_pattern([
        "true", "false", "nil", "string", "int", "int64", "float64",
        "bool", "byte", "rune", "error", "make", "new", "len", "cap",
        "append", "copy", "delete", "panic", "recover", "print",
    ])),
    ("keyword", keyword_pattern([
        "package", "import", "func", "return", "if", "else", "for",
        "range", "go", "defer", "var", "const", "type", "struct",
        "interface", "map", "chan", "select", "case", "switch",
        "break", "continue", "fallthrough", "default",
    ])),
    NUMBER_RULE,
    FUNCTION_RULE,
]

C_LIKE = [
    ("comment", r"//.*$|/\*.*\*/"),
    ("string", r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''),
    ("builtin", keyword_pattern([
        "int", "long", "short", "char", "float", "double", "void",
        "bool", "size_t", "string", "auto", "nullptr", "NULL",
        "true", "false",
    ])),
    ("keyword", keyword_pattern([
        "if", "else", "for", "while", "do", "switch", "case", "default",
        "break", "continue", "return", "struct", "class", "enum",
        "typedef", "namespace", "public", "private", "protected",
        "static", "const", "virtual", "template", "typename", "new",
        "delete", "this", "try", "catch", "throw", "using", "package",
        "import", "func", "fn", "impl", "let", "mut", "match",
    ])),
    NUMBER_RULE,
    FUNCTION_RULE,
]

JSON = [
    ("string", r'"(?:\\.|[^"\\])*"'),
    ("keyword", keyword_pattern(["true", "false", "null"])),
    NUMBER_RULE,
]

YAML = [
    ("comment", r"#.*$"),
    ("attribute", r"^\s*[\w.-]+(?=\s*:)"),
    STRING_RULE,
    ("keyword", keyword_pattern(["true", "false", "null", "yes", "no"])),
    NUMBER_RULE,
]

HTML = [
    ("comment", r"<!--.*-->"),
    ("tag", r"</?[\w:-]+"),
    ("attribute", r"\b[\w:-]+(?==)"),
    STRING_RULE,
]

CSS = [
    ("comment", r"/\*.*\*/"),
    ("tag", r"[.#][\w-]+"),
    ("attribute", r"[\w-]+(?=\s*:)"),
    ("number", r"#[\da-fA-F]{3,8}\b|\b\d+(?:px|rem|em|%)?\b"),
    STRING_RULE,
]

SQL = [
    ("comment", r"--.*$"),
    STRING_RULE,
    ("keyword", keyword_pattern([
        "SELECT", "FROM", "WHERE", "INSERT", "INTO", "VALUES", "UPDATE",
        "SET", "DELETE", "CREATE", "TABLE", "DROP", "ALTER", "JOIN",
        "LEFT", "RIGHT", "INNER", "ON", "GROUP", "ORDER", "BY", "HAVING",
        "LIMIT", "AS", "AND", "OR", "NOT", "NULL", "IS", "IN", "DISTINCT",
    ])),
    NUMBER_RULE,
    FUNCTION_RULE,
]

BASH = [
    ("comment", r"#.*$"),
    STRING_RULE,
    ("attribute", r"\$\{?\w+\}?"),
    ("keyword", keyword_pattern([
        "if", "then", "else", "elif", "fi", "for", "in", "do", "done",
        "while", "case", "esac", "function", "return", "echo", "export",
        "local", "source", "cd", "exit",
    ])),
]

RULES = {
    "python": PYTHON,
    "javascript": JAVASCRIPT,
    "go": GO,
    "c": C_LIKE,
    "cpp": C_LIKE,
    "java": C_LIKE,
    "csharp": C_LIKE,
    "rust": C_LIKE,
    "json": JSON,
    "yaml": YAML,
    "html": HTML,
    "css": CSS,
    "sql": SQL,
    "bash": BASH,
}

LANGUAGE_ALIASES = {
    "py": "python",
    "js": "javascript",
    "ts": "javascript",
    "typescript": "javascript",
    "jsx": "javascript",
    "tsx": "javascript",
    "golang": "go",
    "c++": "cpp",
    "cs": "csharp",
    "rs": "rust",
    "yml": "yaml",
    "sh": "bash",
    "shell": "bash",
    "zsh": "bash",
    "xml": "html",
}

EXTENSION_LANGUAGES = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "javascript",
    ".jsx": "javascript",
    ".tsx": "javascript",
    ".go": "go",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".html": "html",
    ".css": "css",
    ".sql": "sql",
    ".sh": "bash",
    ".c": "c",
    ".cpp": "cpp",
    ".h": "c",
    ".java": "java",
    ".cs": "csharp",
    ".rs": "rust",
}

_CODE_BLOCK_RE = re.compile(r"<pre><code([^>]*)>(.*?)</code></pre>", re.DOTALL)
_LANGUAGE_CLASS_RE = re.compile(r"language-([\w+#.-]+)")


def normalize_language(language):
    """نام یا پسوند زبان را به کلید استاندارد تبدیل میکند."""

    if not language:
        return None

    value = language.strip().lower().lstrip(".")
    return LANGUAGE_ALIASES.get(value, value if value in RULES else None)


def language_from_extension(extension):
    """پسوند فایل را به زبان قابل هایلایت تبدیل میکند."""

    return EXTENSION_LANGUAGES.get(extension.lower())


def highlight_code(source, language):
    """متن ساده را به HTML رنگی تبدیل میکند.

    تمام تکهها با html.escape نوشته میشوند تا حتی اگر متن مدل شامل
    تگ HTML باشد، دوباره بهعنوان کد امن درج شود.
    """

    rules = RULES.get(normalize_language(language), [])

    if not rules:
        return html.escape(source)

    # ترکیب الگوها باعث میشود هر کاراکتر تنها یکبار رنگبندی شود و
    # الگویی که زودتر آمده (مثلاً کامنت) بر رشتهها اولویت داشته باشد.
    combined = re.compile(
        "|".join(
            f"(?P<g{index}>{pattern})"
            for index, (_, pattern) in enumerate(rules)
        ),
        re.MULTILINE,
    )

    pieces = []
    position = 0

    for match in combined.finditer(source):
        if match.start() > position:
            pieces.append(html.escape(source[position:match.start()]))

        color = COLORS[rules[int(match.lastgroup[1:])][0]]
        pieces.append(
            f'<span style="color:{color}">'
            f"{html.escape(match.group(0))}"
            "</span>"
        )
        position = match.end()

    pieces.append(html.escape(source[position:]))

    return "".join(pieces)


def highlight_code_blocks(safe_html):
    """بلوکهای کد موجود در HTML پاکشده را رنگی میکند.

    پاکسازی bleach قبل از این تابع انجام میشود؛ بنابراین خروجی این تابع
    تنها شامل span و متن escapeشده است و امن باقی میماند.
    """

    def replace(match):
        language_match = _LANGUAGE_CLASS_RE.search(match.group(1))
        language = (
            normalize_language(language_match.group(1))
            if language_match else None
        )

        if language is None:
            return match.group(0)

        source = html.unescape(match.group(2))
        return f"<pre><code>{highlight_code(source, language)}</code></pre>"

    return _CODE_BLOCK_RE.sub(replace, safe_html)


def detect_language(text):
    """برای متن چسباندهشده در ورودی، زبان احتمالی را حدس میزند.

    تشخیص محافظهکارانه است تا پیامهای عادی فارسی رنگبندی نشوند.
    """

    sample = text.lstrip()[:300]

    if not sample or sample.startswith("/"):
        return None

    if sample.startswith(("{", "[")) and '"' in sample:
        return "json"

    if re.search(r"^\s*(?:import |from \w+ import |def |class )", sample, re.MULTILINE):
        return "python"

    if re.search(r"^\s*(?:package main|func \w+\s*\()", sample, re.MULTILINE):
        return "go"

    if re.search(r"\b(?:function|const|let|var|=>)\b", sample):
        return "javascript"

    if "#include" in sample or re.search(r"\bint\s+main\s*\(", sample):
        return "cpp"

    if re.search(r"^\s*<[!a-zA-Z]", sample):
        return "html"

    if re.search(r"^\s*(?:SELECT|INSERT|UPDATE|CREATE)\b", sample, re.IGNORECASE):
        return "sql"

    return None


class CodeHighlighter(QSyntaxHighlighter):
    """اعمال همان الگوها بر سند ورودی چت."""

    def __init__(self, document):
        super().__init__(document)
        self._rules = []

    def set_language(self, language):
        """قواعد رنگبندی را بر اساس زبان مشخصشده میسازد."""

        rules = RULES.get(normalize_language(language), [])
        self._rules = []

        for name, pattern in rules:
            expression = QRegularExpression(pattern)
            char_format = QTextCharFormat()
            char_format.setForeground(QColor(COLORS[name]))
            self._rules.append((expression, char_format))

        self.rehighlight()

    def highlightBlock(self, text):
        """هر خط را با الگوهای زبان انتخابشده رنگ میکند."""

        for expression, char_format in self._rules:
            iterator = expression.globalMatch(text)

            while iterator.hasNext():
                match = iterator.next()
                self.setFormat(
                    match.capturedStart(),
                    match.capturedLength(),
                    char_format,
                )
