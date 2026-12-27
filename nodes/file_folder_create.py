"""
Create Folder — create a folder on disk, parents included.

Already there is fine by default: the item just says it existed. Turn
'exist_ok' off if a folder that's already there should count as an error.

SETTINGS
========
path     : the folder to create
exist_ok : a folder that already exists is fine, not an error
"""
import os
import sys

from node_base import Node

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class FolderCreateNode(Node):
    TYPE = "file.folder_create"
    TITLE = "Create Folder"
    CATEGORY = "action"
    INPUTS = 1
    OUTPUTS = 1
    PARAMS = [
        {"key": "path", "label": "Folder path", "type": "text", "default": "",
         "desc": "The folder to create. Missing parent folders are made too. "
                 "~ works. Expressions allowed.",
         "example": "~/screens/{{ $json.day }}"},

        {"key": "exist_ok", "label": "Already there is fine", "type": "bool",
         "default": True,
         "desc": "On: an existing folder is just reported. "
                 "Off: it's reported as an error."},
    ]

    def _resolve_path(self, raw, j):
        p = self.rexpr(raw, j)
        if p is None:
            return ""
        p = str(p).strip()
        if not p:
            return ""
        return os.path.abspath(os.path.expanduser(os.path.expandvars(p)))

    def run(self, items):
        exist_ok = bool(self.p("exist_ok", True))
        out = []
        for it in (items or [{"json": {}}]):
            j = dict(it.get("json", {})) if isinstance(it.get("json", {}), dict) else {}

            path = self._resolve_path(self.p("path", ""), j)
            if not path:
                j["error"] = "Create Folder: no path given"
                out.append({"json": j})
                continue

            if os.path.exists(path) and not os.path.isdir(path):
                j["error"] = f"Create Folder: '{path}' exists and is a file"
                out.append({"json": j})
                continue

            existed = os.path.isdir(path)
            if existed and not exist_ok:
                j["error"] = f"Create Folder: '{path}' already exists"
                out.append({"json": j})
                continue

            try:
                os.makedirs(path, exist_ok=True)
                j["folder_path"] = path
                j["created"] = not existed
                j["existed"] = existed
            except Exception as e:
                j["error"] = f"Create Folder failed: {type(e).__name__}: {e}"
            out.append({"json": j})
        return out
