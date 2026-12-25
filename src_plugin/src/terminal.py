import threading

from android.graphics import Color, Typeface
from android.graphics.drawable import GradientDrawable
from android.view import Gravity, View
from android.widget import EditText, HorizontalScrollView, LinearLayout, ScrollView, TextView
from android_utils import run_on_ui_thread
from client_utils import get_last_fragment
from java import dynamic_proxy
from org.telegram.messenger import AndroidUtilities
from org.telegram.ui.ActionBar import BottomSheet, Theme

from . import i18n, shz

EXAMPLES = ("id", "getprop ro.product.model", "pm list packages -3", "dumpsys battery")
SYMBOLS = ("-", ".", "/", "|", "*", "\"", "'", "&", "_", ">")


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

    root = LinearLayout(activity)
    root.setOrientation(LinearLayout.VERTICAL)
    root.setPadding(dp(14), dp(14), dp(14), dp(10))

    title = label(activity, i18n.tr("Терминал", "Terminal"), main, 19)
    title.setGravity(Gravity.CENTER)
    root.addView(title, LinearLayout.LayoutParams(-1, -2))
    status = label(activity, status_text(None), accent, 13)
    status.setGravity(Gravity.CENTER)
    status.setPadding(0, dp(4), 0, dp(10))
    root.addView(status, LinearLayout.LayoutParams(-1, -2))

    scroll = ScrollView(activity)
    scroll.setBackground(rounded(Color.BLACK, 16))
    body = LinearLayout(activity)
    body.setOrientation(LinearLayout.VERTICAL)
    body.setPadding(dp(12), dp(12), dp(12), dp(12))
    scroll.addView(body)
    root.addView(scroll, LinearLayout.LayoutParams(-1, dp(280)))

    def row(views_text, click):
        strip = HorizontalScrollView(activity)
        line = LinearLayout(activity)
        for text in views_text:
            item = label(activity, text, main, 16, lambda t=text: click(t))
            item.setPadding(dp(14), dp(10), dp(14), dp(10))
            line.addView(item)
        strip.addView(line)
        return strip

    edit = EditText(activity)
    edit.setHint(i18n.tr("Команда shell", "Shell command"))
    edit.setTextColor(main)
    edit.setHintTextColor(Theme.getColor(Theme.key_dialogTextGray3))
    edit.setTextSize(1, 15)
    edit.setTypeface(Typeface.MONOSPACE)
    edit.setSingleLine(True)
    edit.setBackground(None)

    def insert(symbol):
        edit.getText().insert(max(0, edit.getSelectionStart()), symbol)

    def output(text):
        view = label(activity, text, Color.WHITE, 12)
        view.setTypeface(Typeface.MONOSPACE)
        view.setTextIsSelectable(True)
        view.setPadding(0, 0, 0, dp(8))
        body.addView(view)
        run_on_ui_thread(lambda: scroll.fullScroll(View.FOCUS_DOWN), delay=50)

    def execute(cmd=None):
        cmd = (cmd or str(edit.getText().toString())).strip()
        if not cmd:
            return
        if not shz.log:
            body.removeAllViews()
        edit.setText("")

        def work():
            code, text = shz.run(cmd, timeout=timeout)
            done = f"$ {cmd}\n{text[:6000]}\n[{shz.last_backend} · exit {code}]"
            run_on_ui_thread(lambda: output(done))

        threading.Thread(target=work, daemon=True).start()

    if shz.log:
        for item in list(shz.log)[-10:]:
            output(f"$ {item['cmd']}\n{item['output'][:1500]}\n[{item['backend']} · exit {item['code']}]")
    else:
        hint = label(activity, i18n.tr("Введите команду или нажмите на пример", "Type a command or tap an example"),
                     Color.GRAY, 13)
        hint.setGravity(Gravity.CENTER)
        hint.setPadding(0, dp(50), 0, dp(10))
        body.addView(hint, LinearLayout.LayoutParams(-1, -2))
        for example in EXAMPLES:
            item = label(activity, example, accent, 14, lambda c=example: execute(c))
            item.setTypeface(Typeface.MONOSPACE)
            item.setGravity(Gravity.CENTER)
            item.setPadding(0, dp(9), 0, dp(9))
            body.addView(item, LinearLayout.LayoutParams(-1, -2))

    root.addView(row(SYMBOLS, insert))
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
    builder.show()

    def probe():
        state = shz.probe()
        run_on_ui_thread(lambda: status.setText(status_text(state)))

    threading.Thread(target=probe, daemon=True).start()
