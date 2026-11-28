"""DeltaXUtils: Gamma/DeltaX 资源格式后端。

最低 Python 版本: 3.10(`pyproject.toml` 的 ``requires-python`` 同步维护)。
"""

import sys

__version__ = "0.1.0"

MIN_PYTHON = (3, 10)
PYTHON_REQUIRES = ">=3.10"

if sys.version_info < MIN_PYTHON:
    raise RuntimeError(
        "DeltaXUtils 需要 Python %s 或更高版本(当前 %s)"
        % (PYTHON_REQUIRES, sys.version.split()[0]))
