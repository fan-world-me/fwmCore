import sys
import types


class Companion:
    defaults = {
        "autoupdates_tasks": list,
        "pending_commands": dict,
        "restart_notice_shown": bool,
    }

    def __init__(self):
        module = sys.modules.get(COMPANION_MODULE_NAME)
        if module is None:
            module = sys.modules.setdefault(COMPANION_MODULE_NAME, types.ModuleType(COMPANION_MODULE_NAME))

        for key, factory in self.defaults.items():
            if not hasattr(module, key):
                setattr(module, key, factory())
        self.module = module


COMPANION_MODULE_NAME = "zwylib_companion"
companion = Companion()
