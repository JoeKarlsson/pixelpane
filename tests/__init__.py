"""Runs before any test module: point pixelpane at a scratch board, then load the
built-in plugins. pixelpane.state reads its folders from the environment at import
time, so this has to happen before a test module imports pixelpane."""
from tests import support

support.load_plugins()
