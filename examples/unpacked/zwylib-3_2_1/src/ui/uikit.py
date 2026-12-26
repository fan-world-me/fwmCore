from ..utils.deprecation import facade_class
from .alerts import AlertButton, AlertDialog
from .bottom_sheet import BottomSheet
from .input_dialogs import BaseInputDialog, StringInputDialog
from .popup import PopupMenuItem, PopupMenuBuilder
from .selector import SelectorDialog


UI = facade_class("UI", {
    "PopupMenuItem": PopupMenuItem,
    "PopupMenuBuilder": PopupMenuBuilder,
    "AlertButton": AlertButton,
    "AlertDialog": AlertDialog,
    "BaseInputDialog": BaseInputDialog,
    "StringInputDialog": StringInputDialog,
    "SelectorDialog": SelectorDialog,
    "BottomSheet": BottomSheet,
})
