import threading

from android.graphics import Color, Typeface
from android.graphics.drawable import GradientDrawable
from android.text.method import PasswordTransformationMethod
from android.view import Gravity, View
from android.widget import EditText, HorizontalScrollView, ImageView, LinearLayout, PopupWindow, ScrollView, TextView
from android_utils import copy_to_clipboard, run_on_ui_thread
from client_utils import get_last_fragment
from java import dynamic_proxy
from org.telegram.messenger import AndroidUtilities, UserConfig
from org.telegram.ui.ActionBar import BottomSheet, Theme
from ui.bulletin import BulletinHelper

from . import i18n, pyconsole, remote, shz
from .safe import report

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


def notify(text, ok=True):
    fn = BulletinHelper.show_info if ok else BulletinHelper.show_error
    run_on_ui_thread(lambda: fn(text))


def session_sheet(activity, settings, timeout):
    main = Theme.getColor(Theme.key_dialogTextBlack)
    gray = Theme.getColor(Theme.key_dialogTextGray3)
    card = Theme.getColor(Theme.key_dialogSearchBackground)
    accent = Theme.getColor(Theme.key_featuredStickers_addButton)
    on_accent = Theme.getColor(Theme.key_featuredStickers_buttonText)
    running = remote.active()
    sheet = [None]

    root = LinearLayout(activity)
    root.setOrientation(LinearLayout.VERTICAL)
    root.setPadding(dp(18), dp(18), dp(18), dp(14))

    def add(view, top=0):
        params = LinearLayout.LayoutParams(-1, -2)
        params.topMargin = dp(top)
        root.addView(view, params)

    add(label(activity, i18n.tr("Удалённая сессия", "Remote session"), main, 20))
    add(label(activity, i18n.tr("● Запущена", "● Running") if running else i18n.tr("● Остановлена", "● Stopped"),
              accent if running else gray, 13), 4)
    add(label(activity, i18n.tr(
        "Терминал через твоего бота из @BotFather. Отвечает только тебе и только после ключа. "
        "Не показывай никому токен: это доступ к выполнению кода на телефоне.",
        "Terminal via your own @BotFather bot. It answers only you, after the key. "
        "Never share the token: it leads to code execution on this phone."), gray, 13), 10)

    add(label(activity, i18n.tr("Токен бота", "Bot token"), accent, 13), 16)
    field = EditText(activity)
    field.setSingleLine(True)
    field.setTransformationMethod(PasswordTransformationMethod.getInstance())
    field.setHint("123456:ABC…")
    field.setText(str(settings.get_setting("remote_token", "") or ""))
    field.setTextColor(main)
    field.setHintTextColor(gray)
    field.setTextSize(1, 15)
    field.setBackground(rounded(card, 14))
    field.setPadding(dp(14), dp(12), dp(14), dp(12))
    add(field, 6)

    def button(text, color, background, action, top):
        view = label(activity, text, color, 15, action)
        view.setGravity(Gravity.CENTER)
        view.setPadding(0, dp(13), 0, dp(13))
        view.setBackground(rounded(background, 24))
        add(view, top)

    def start():
        token = str(field.getText().toString()).strip()
        if not token:
            notify(i18n.tr("Вставь токен бота", "Paste the bot token"), False)
            return
        settings.set_setting("remote_token", token)
        sheet[0].dismiss()
        remote_start(token, timeout)

    def stop():
        remote.stop()
        sheet[0].dismiss()
        notify(i18n.tr("Сессия остановлена", "Session stopped"))

    button(i18n.tr("Перезапустить", "Restart") if running else i18n.tr("Запустить", "Start"),
           on_accent, accent, start, 18)
    if running:
        button(i18n.tr("Остановить", "Stop"), main, card, stop, 8)

    builder = BottomSheet.Builder(activity, True)
    builder.setCustomView(root)
    sheet[0] = builder.show()


def remote_start(token, timeout):
    owner = UserConfig.getInstance(UserConfig.selectedAccount).getClientUserId()

    def started(name):
        if name is None:
            notify(i18n.tr("Бот не подключился: проверь токен и сеть", "Bot failed: check token and network"), False)
        else:
            notify(i18n.tr("Отправь боту @%s скопированную команду", "Send the copied command to @%s") % name)

    session_key = remote.start(token, owner, lambda cmd: pyconsole.execute(cmd, timeout), started)
    copy_to_clipboard("/auth " + session_key)


def popup_menu(activity, anchor, groups):
    main = Theme.getColor(Theme.key_dialogTextBlack)
    box = LinearLayout(activity)
    box.setOrientation(LinearLayout.VERTICAL)
    box.setBackground(rounded(Theme.getColor(Theme.key_dialogSearchBackground), 16))
    popup = PopupWindow(box, dp(240), -2, True)

    def pick(action):
        popup.dismiss()
        try:
            action()
        except Exception:
            report("terminal menu")

    for index, group in enumerate(groups):
        if index:
            gap = View(activity)
            gap.setBackgroundColor(Theme.getColor(Theme.key_dialogBackground))
            box.addView(gap, LinearLayout.LayoutParams(-1, dp(8)))
        for icon, text, action in group:
            line = LinearLayout(activity)
            line.setGravity(Gravity.CENTER_VERTICAL)
            line.setPadding(dp(16), dp(12), dp(16), dp(12))
            try:
                from org.telegram.messenger import R
                image = ImageView(activity)
                image.setImageResource(getattr(R.drawable, icon))
                image.setColorFilter(main)
                line.addView(image, LinearLayout.LayoutParams(dp(24), dp(24)))
            except Exception:
                report("terminal icon")
            item = label(activity, text, main, 15)
            item.setPadding(dp(16), 0, 0, 0)
            line.addView(item)
            line.setOnClickListener(Click(lambda a=action: pick(a)))
            box.addView(line, LinearLayout.LayoutParams(-1, -2))
    popup.showAsDropDown(anchor, -dp(200), 0)


def show(timeout=shz.TIMEOUT, settings=None):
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

    def execute(cmd=None):
        cmd = (cmd or str(edit.getText().toString())).strip()
        if not cmd:
            return
        edit.setText("")
        history.append(cmd)
        pointer[0] = len(history)
        if cmd.lower() in ("clear", "/clear"):
            run_on_ui_thread(clear)
            return
        run_on_ui_thread(lambda: append("> " + cmd, accent))

        def work():
            try:
                result = pyconsole.execute(cmd, timeout)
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

    def copy_key():
        key = remote.key()
        if key:
            copy_to_clipboard("/auth " + key)
        else:
            notify(i18n.tr("Сессия не запущена", "No active session"), False)

    def open_menu():
        groups = [[
            ("msg_copy", i18n.tr("Скопировать всё", "Copy all"), lambda: copy_to_clipboard("\n".join(buffer))),
            ("msg_clear", i18n.tr("Очистить", "Clear"), clear),
            ("msg_retry", i18n.tr("Сбросить консоль", "Reset console"), lambda: execute("reset")),
        ]]
        if settings is not None:
            groups.append([
                ("msg_bot", i18n.tr("Удалённая сессия", "Remote session"),
                 lambda: session_sheet(activity, settings, timeout)),
                ("msg_link", i18n.tr("Скопировать ключ", "Copy key"), copy_key),
            ])
        popup_menu(activity, more, groups)

    more.setOnClickListener(Click(open_menu))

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
