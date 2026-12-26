from android.text import TextUtils
from android.view import Gravity, View
from android_utils import run_on_ui_thread
from android.widget import LinearLayout, ScrollView
from org.telegram.messenger import AndroidUtilities
from org.telegram.ui.ActionBar import BottomSheet, Theme

from . import i18n
from .terminal import Click, dp, label, rounded


def show(activity, title, subtitle, entries, options, action, confirm):
    main = Theme.getColor(Theme.key_dialogTextBlack)
    gray = Theme.getColor(Theme.key_dialogTextGray3)
    card = Theme.getColor(Theme.key_dialogSearchBackground)
    accent = Theme.getColor(Theme.key_featuredStickers_addButton)
    on_accent = Theme.getColor(Theme.key_featuredStickers_buttonText)

    selected = {entry[0]: True for entry in entries}
    chosen = {key: bool(default) for key, _, default in options}
    boxes = {}

    def line(width=-1, height=-2, weight=0.0, bottom=0):
        params = LinearLayout.LayoutParams(width, height, weight)
        params.bottomMargin = dp(bottom)
        return params

    def row(bottom=4):
        view = LinearLayout(activity)
        view.setGravity(Gravity.CENTER_VERTICAL)
        view.setBackground(rounded(card, 14))
        view.setPadding(dp(16), dp(12), dp(14), dp(12))
        return view

    def paint_box(box, on):
        box.setText("✓" if on else "")
        box.setBackground(rounded(accent if on else gray, 7))

    def paint_switch(knob, on):
        knob.setGravity((Gravity.RIGHT if on else Gravity.LEFT) | Gravity.CENTER_VERTICAL)
        knob.setBackground(rounded(accent if on else gray, 14))

    def update():
        count = sum(selected.values())
        button.setText(f"{action} ({count})")
        button.setAlpha(1.0 if count else 0.5)
        every.setText(i18n.tr("Снять все", "Clear all") if count == len(selected)
                      else i18n.tr("Выбрать все", "Select all"))

    def toggle(pid):
        selected[pid] = not selected[pid]
        paint_box(boxes[pid], selected[pid])
        update()

    def toggle_all():
        value = not all(selected.values())
        for pid in selected:
            selected[pid] = value
        for pid, box in boxes.items():
            paint_box(box, value)
        update()

    root = LinearLayout(activity)
    root.setOrientation(LinearLayout.VERTICAL)
    root.setPadding(dp(14), dp(14), dp(14), dp(14))

    head = LinearLayout(activity)
    head.setGravity(Gravity.CENTER_VERTICAL)
    head.addView(label(activity, title, main, 20), line(0, weight=1.0))
    every = label(activity, "", main, 13, toggle_all)
    every.setPadding(dp(14), dp(8), dp(14), dp(8))
    every.setBackground(rounded(card, 18))
    head.addView(every, line(-2))
    root.addView(head, line(bottom=6))
    root.addView(label(activity, subtitle, gray, 13), line(bottom=10))

    items = LinearLayout(activity)
    items.setOrientation(LinearLayout.VERTICAL)

    def one_line(view):
        view.setSingleLine(True)
        view.setEllipsize(TextUtils.TruncateAt.END)

    def add_row(pid, name, version):
        parts = version.split()
        short = parts[0] if parts else "?"
        if len(short) > 10:
            short = short[:10] + "…"
        long = len(name) > 22 or short != version

        item = LinearLayout(activity)
        item.setOrientation(LinearLayout.VERTICAL)
        item.setBackground(rounded(card, 14))
        item.setPadding(dp(16), dp(12), dp(14), dp(12))
        top = LinearLayout(activity)
        top.setGravity(Gravity.CENTER_VERTICAL)
        title_view = label(activity, name, main, 15)
        one_line(title_view)
        top.addView(title_view, line(0, weight=1.0))
        chip = label(activity, "v" + short + (" ▾" if long else ""), main, 12)
        one_line(chip)
        chip.setPadding(dp(8), dp(3), dp(8), dp(3))
        chip.setBackground(rounded(Theme.multAlpha(accent, 0.25), 10))
        top.addView(chip, line(-2))
        box = label(activity, "", on_accent, 14)
        box.setGravity(Gravity.CENTER)
        paint_box(box, selected[pid])
        params = line(dp(24), dp(24))
        params.leftMargin = dp(10)
        top.addView(box, params)
        boxes[pid] = box
        item.addView(top, line())

        if long:
            # выпадающий блок создаётся только по нажатию
            detail = []

            def expand():
                if not detail:
                    view = label(activity, f"{name}\nv{version}", gray, 13)
                    view.setPadding(0, dp(8), 0, 0)
                    item.addView(view, line())
                    detail.append(view)
                    return
                hidden = detail[0].getVisibility() == View.GONE
                detail[0].setVisibility(View.VISIBLE if hidden else View.GONE)

            chip.setOnClickListener(Click(expand))
        item.setOnClickListener(Click(lambda: toggle(pid)))
        items.addView(item, line(bottom=4))

    def add_batch(start):
        for entry in entries[start:start + 12]:
            add_row(*entry)
        if start + 12 < len(entries):
            run_on_ui_thread(lambda: add_batch(start + 12), delay=16)

    add_batch(0)
    scroll = ScrollView(activity)
    scroll.addView(items)
    height = min(len(entries) * dp(54), int(AndroidUtilities.displaySize.y * 0.45))
    root.addView(scroll, line(height=height, bottom=10))

    for key, text, _ in options:
        item = row()
        item.addView(label(activity, text, main, 15), line(0, weight=1.0))
        knob = label(activity, "●", on_accent, 16)
        knob.setPadding(dp(5), 0, dp(5), 0)
        paint_switch(knob, chosen[key])
        item.addView(knob, line(dp(46), dp(26)))

        def flip(k=key, view=knob):
            chosen[k] = not chosen[k]
            paint_switch(view, chosen[k])

        item.setOnClickListener(Click(flip))
        root.addView(item, line(bottom=4))

    sheet = [None]

    def done():
        picked = [pid for pid, on in selected.items() if on]
        if not picked:
            return
        sheet[0].dismiss()
        confirm(picked, dict(chosen))

    button = label(activity, "", on_accent, 16, done)
    button.setGravity(Gravity.CENTER)
    button.setPadding(0, dp(14), 0, dp(14))
    button.setBackground(rounded(accent, 24))
    params = line()
    params.topMargin = dp(8)
    root.addView(button, params)
    update()

    builder = BottomSheet.Builder(activity, False)
    builder.setCustomView(root)
    sheet[0] = builder.create()
    try:
        # иначе свайп по списку закрывает шторку
        sheet[0].setCanDismissWithSwipe(False)
    except Exception:
        pass
    sheet[0].show()
