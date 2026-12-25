import threading

from android.graphics import Color, Typeface
from android.graphics.drawable import GradientDrawable
from android.view import Gravity, View
from android.widget import EditText, HorizontalScrollView, LinearLayout, ScrollView, TextView
from android_utils import copy_to_clipboard, run_on_ui_thread
from client_utils import get_last_fragment
from java import dynamic_proxy
from org.telegram.messenger import AndroidUtilities
from org.telegram.ui.ActionBar import BottomSheet, Theme

from . import i18n, pyconsole, shz

EXAMPLES = ("help", "1 + 1", "hooks", "events")
SYMBOLS = ("↑", "↓", "→", ".", "(", ")", "'", '"', "-", "_")


class Click(dynamic_proxy(View.OnClickListener)):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def onClick(self, view):
        self.fn()


def dp(value):
    return AndroidUtilities.dp(value)


def rounded(color, radius):
    shape = GradientDrawable()
    shape.setColor(color)
    shape.setCornerRadius(dp(radius))
    return shape


def label(ctx, text, color, size=14, click=None):
    view = TextView(ctx)
    view.setText(text)
    view.setTextColor(color)
    view.setTextSize(1, size)
    if click:
        view.setOnClickListener(Click(click))
    return view


def status_text(state):
    return {
        "ok": i18n.tr("● Shizuku работает", "● Shizuku is working"),
        "off": i18n.tr("● Shizuku не запущен или нет доступа", "● Shizuku is not running or no access"),
        "missing": i18n.tr("● Shizuku не установлен", "● Shizuku is not installed"),
        None: i18n.tr("● Проверка Shizuku…", "● Checking Shizuku…"),
    }[state]


def show(timeout=shz.TIMEOUT):
    fragment = get_last_fragment()
    activity = fragment.getParentActivity() if fragment else None
    if activity is None:
        return
    main = Theme.getColor(Theme.key_dialogTextBlack)
    accent = Theme.getColor(Theme.key_dialogTextBlue)
    field = Theme.getColor(Theme.key_dialogSearchBackground)
    menu_bg = Theme.getColor(Theme.key_dialogBackground)

    root = LinearLayout(activity)
    root.setOrientation(LinearLayout.VERTICAL)
    root.setPadding(dp(12), dp(10), dp(12), dp(10))

    head = LinearLayout(activity)
    head.setGravity(Gravity.CENTER_VERTICAL)
    close = label(activity, "✕", main, 20)
    close.setPadding(dp(8), dp(6), dp(12), dp(6))
    head.addView(close, LinearLayout.LayoutParams(-2, -2))
    title = label(activity, i18n.tr("Терминал", "Terminal"), main, 19)
    title.setGravity(Gravity.CENTER)
    head.addView(title, LinearLayout.LayoutParams(0, -2, 1.0))
    more = label(activity, "⋮", main, 22)
    more.setPadding(dp(12), dp(4), dp(8), dp(6))
    head.addView(more, LinearLayout.LayoutParams(-2, -2))
    root.addView(head, LinearLayout.LayoutParams(-1, -2))

    menu = LinearLayout(activity)
    menu.setOrientation(LinearLayout.VERTICAL)
    menu.setBackground(rounded(menu_bg, 12))
    menu.setPadding(dp(6), dp(4), dp(6), dp(4))
    menu.setVisibility(View.GONE)
    root.addView(menu, LinearLayout.LayoutParams(dp(210), -2, Gravity.RIGHT))

    status = label(activity, status_text(None), accent, 12)
    status.setGravity(Gravity.CENTER)
    status.setPadding(0, dp(4), 0, dp(8))
    root.addView(status, LinearLayout.LayoutParams(-1, -2))

    scroll = ScrollView(activity)
    scroll.setBackground(rounded(Color.BLACK, 16))
    body = LinearLayout(activity)
    body.setOrientation(LinearLayout.VERTICAL)
    body.setPadding(dp(12), dp(12), dp(12), dp(12))
    scroll.addView(body)
    root.addView(scroll, LinearLayout.LayoutParams(-1, dp(340)))

    edit = EditText(activity)
    edit.setHint(i18n.tr("Команда или код на Python", "Command or Python code"))
    edit.setTextColor(main)
    edit.setHintTextColor(Theme.getColor(Theme.key_dialogTextGray3))
    edit.setTextSize(1, 15)
    edit.setTypeface(Typeface.MONOSPACE)
    edit.setSingleLine(True)
    edit.setBackground(None)

    history = []
    pointer = [0]
    buffer = []
    sheet = [None]

    def append(text, color):
        view = label(activity, text, color, 12)
        view.setTypeface(Typeface.MONOSPACE)
        view.setTextIsSelectable(True)
        view.setPadding(0, 0, 0, dp(8))
        body.addView(view)
        buffer.append(text)
        run_on_ui_thread(lambda: scroll.fullScroll(View.FOCUS_DOWN), delay=50)

    def clear():
        body.removeAllViews()
        buffer.clear()

    def insert(symbol):
        pos = max(0, edit.getSelectionStart())
        if symbol == "↑":
            if history:
                pointer[0] = max(0, pointer[0] - 1)
                edit.setText(history[pointer[0]])
                edit.setSelection(len(history[pointer[0]]))
        elif symbol == "↓":
            if history:
                pointer[0] = min(len(history), pointer[0] + 1)
                text = history[pointer[0]] if pointer[0] < len(history) else ""
                edit.setText(text)
                edit.setSelection(len(text))
        elif symbol == "→":
            edit.getText().insert(pos, "    ")
        else:
            edit.getText().insert(pos, symbol)

    def toggle_menu():
        menu.setVisibility(View.VISIBLE if menu.getVisibility() == View.GONE else View.GONE)

    def execute(cmd=None):
        cmd = (cmd or str(edit.getText().toString())).strip()
        if not cmd:
            return
        edit.setText("")
        menu.setVisibility(View.GONE)
        history.append(cmd)
        pointer[0] = len(history)
        if cmd.lower() in ("clear", "/clear"):
            run_on_ui_thread(clear)
            return
        run_on_ui_thread(lambda: append("> " + cmd, accent))

        def work():
            try:
                result = pyconsole.execute(cmd)
            except BaseException as exc:
                result = repr(exc)
            if result == "\x00clear":
                run_on_ui_thread(clear)
            elif result:
                run_on_ui_thread(lambda: append(result, Color.WHITE))

        threading.Thread(target=work, daemon=True).start()

    def row(views_text, click):
        strip = HorizontalScrollView(activity)
        line = LinearLayout(activity)
        for text in views_text:
            item = label(activity, text, accent, 16, lambda t=text: click(t))
            item.setPadding(dp(14), dp(8), dp(14), dp(8))
            line.addView(item)
        strip.addView(line)
        return strip

    for text, action in (
        (i18n.tr("Скопировать всё", "Copy all"), lambda: copy_to_clipboard("\n".join(buffer))),
        (i18n.tr("Очистить", "Clear"), clear),
        (i18n.tr("Сбросить сессию", "Reset session"), lambda: execute("reset")),
    ):
        item = label(activity, text, main, 15, lambda a=action: (toggle_menu(), a()))
        item.setPadding(dp(14), dp(11), dp(14), dp(11))
        menu.addView(item, LinearLayout.LayoutParams(-1, -2))

    hint = label(activity, i18n.tr("Введите команду или код на Python", "Type a command or Python code"),
                 Color.GRAY, 13)
    hint.setGravity(Gravity.CENTER)
    hint.setPadding(0, dp(36), 0, dp(8))
    body.addView(hint, LinearLayout.LayoutParams(-1, -2))
    for example in EXAMPLES:
        item = label(activity, example, accent, 14, lambda c=example: execute(c))
        item.setTypeface(Typeface.MONOSPACE)
        item.setGravity(Gravity.CENTER)
        item.setPadding(0, dp(7), 0, dp(7))
        body.addView(item, LinearLayout.LayoutParams(-1, -2))

    root.addView(row(SYMBOLS, insert), LinearLayout.LayoutParams(-1, -2))
    bar = LinearLayout(activity)
    bar.setGravity(Gravity.CENTER_VERTICAL)
    bar.setBackground(rounded(field, 22))
    bar.setPadding(dp(12), 0, dp(6), 0)
    bar.addView(edit, LinearLayout.LayoutParams(0, -2, 1.0))
    send = label(activity, "➤", accent, 22, execute)
    send.setPadding(dp(12), dp(8), dp(12), dp(8))
    bar.addView(send)
    root.addView(bar, LinearLayout.LayoutParams(-1, -2))

    builder = BottomSheet.Builder(activity, True)
    builder.setCustomView(root)
    sheet[0] = builder.show()
    close.setOnClickListener(Click(lambda: sheet[0].dismiss()))

    def probe():
        state = shz.probe()
        text = status_text(state)
        if state == "ok":
            try:
                text += " · " + str(shz.status().get("backend", "rish"))
            except Exception:
                pass
        run_on_ui_thread(lambda: status.setText(text))

    threading.Thread(target=probe, daemon=True).start()
