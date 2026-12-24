#!/usr/bin/env python3
"""Launcher: the code is in ws_constants.py (one import rule: docs/specs/2026-12-03-workspace-restructure.md, stage 2). Runs it in this module's own namespace, so __main__, __file__, argv and exit codes are as before."""
import os as _os
_m = _os.path.join(_os.path.dirname(_os.path.realpath(__file__)), "ws_constants.py")
__doc__ = None
exec(compile(open(_m, encoding="utf-8").read(), _m, "exec"))
