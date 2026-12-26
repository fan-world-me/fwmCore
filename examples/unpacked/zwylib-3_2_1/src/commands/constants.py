import types
from typing import Optional, Any, Union


DEFAULT_COMMAND_PREFIX = "."
ALLOWED_ARG_TYPES = (str, int, float, bool, Any)
ALLOWED_ORIGIN = (Union, Optional, types.UnionType)
