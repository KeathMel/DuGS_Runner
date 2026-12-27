"""
Read Folder — list what's inside a folder.

'Output as' decides the shape:

  items : one OUTPUT ITEM PER FILE (the usual one). Each item has
          file_path, file_name, ext, size, modified, is_folder, so the
          next node can do {{ $json.file_path }} — straight into Read File,
          Move File, Delete File or the Local AI image field.
  list  : one item, the whole listing in a field you choose

'Filter' takes shell patterns like *.png or *.png,*.jpg. 'Sort' picks the
order; newest first is handy for "the last screenshot".

SETTINGS
========
path          : the folder to read
pattern       : which names to keep (*.png, *.txt,*.md). Empty = all
include       : files | folders | both
recursive     : look inside subfolders too
include_hidden: also list names starting with .
sort          : name | newest | oldest | size
limit         : stop after this many. 0 = all
output_as     : items | list
output_field  : the field the listing lands in (list mode)
if_missing    : error | empty | skip
"""
import fnmatch
import os
import sys
from datetime import datetime

from node_base import Node

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class FolderReadNode(Node):
    TYPE = "file.folder_read"
    TITLE = "Read Folder"
    CATEGORY = "action"
    INPUTS = 1
    OUTPUTS = 1
    PARAMS = [
        {"key": "path", "label": "Folder path", "type": "text", "default": "",
         "desc": "The folder to list. ~ works. Expressions allowed.",
         "example": "~/screens"},

        {"key": "pattern", "label": "Filter", "type": "text", "default": "",
         "desc": "Only names matching this. Comma for several. "
                 "Empty = everything.",
         "example": "*.png,*.jpg"},

        {"key": "include", "label": "Include", "type": "select",
         "default": "files", "options": ["files", "folders", "both"],
         "desc": "files = only files. folders = only subfolders. both = all."},

        {"key": "recursive", "label": "Look in subfolders", "type": "bool",
         "default": False,
         "desc": "On: everything below this folder too."},

        {"key": "include_hidden", "label": "Hidden files too", "type": "bool",
         "default": False,
         "desc": "On: names starting with . are listed as well."},

        {"key": "sort", "label": "Sort", "type": "select", "default": "name",
         "options": ["name", "newest", "oldest", "size"],
         "desc": "name = A to Z. newest / oldest = by modified time. "
                 "size = biggest first."},

        {"key": "limit", "label": "Limit", "type": "number", "default": 0,
         "desc": "Stop after this many (after sorting). 0 = all. "
                 "Sort newest + limit 1 = the latest file."},

        {"key": "output_as", "label": "Output as", "type": "select",
         "default": "items", "options": ["items", "list"],
         "desc": "items = one item per file. list = one item with all of them "
                 "in a field."},

        {"key": "output_field", "label": "Output field", "type": "text",
         "default": "files",
         "desc": "Which field the listing lands in.",
         "example": "files",
         "show_if": {"output_as": "list"}},

        {"key": "if_missing", "label": "If it is missing", "type": "select",
         "default": "error", "options": ["error", "empty", "skip"],
         "desc": "error = stop and say so. empty = carry on with nothing. "
                 "skip = drop this item."},
    ]

    def _resolve_path(self, raw, j):
        p = self.rexpr(raw, j)
        if p is None:
            return ""
        p = str(p).strip()
        if not p:
            return ""
        return os.path.abspath(os.path.expanduser(os.path.expandvars(p)))

    @staticmethod
    def _entry(full, root):
        st = os.stat(full)
        is_dir = os.path.isdir(full)
        name = os.path.basename(full)
        return {
            "file_path": full,
            "file_name": name,
            "relative_path": os.path.relpath(full, root),
            "ext": "" if is_dir else os.path.splitext(name)[1].lstrip(".").lower(),
            "size": 0 if is_dir else st.st_size,
            "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            "_mtime": st.st_mtime,
            "is_folder": is_dir,
        }

    def _scan(self, root, patterns, include, recursive, hidden):
        found = []

        def keep(name, is_dir):
            if not hidden and name.startswith("."):
                return False
            if include == "files" and is_dir:
                return False
            if include == "folders" and not is_dir:
                return False
            if patterns and not any(fnmatch.fnmatch(name.lower(), p) for p in patterns):
                return False
            return True

        if recursive:
            for dirpath, dirnames, filenames in os.walk(root):
                if not hidden:
                    dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                for d in dirnames:
                    if keep(d, True):
                        found.append(os.path.join(dirpath, d))
                for f in filenames:
                    if keep(f, False):
                        found.append(os.path.join(dirpath, f))
        else:
            for name in os.listdir(root):
                full = os.path.join(root, name)
                if keep(name, os.path.isdir(full)):
                    found.append(full)
        return found

    def run(self, items):
        raw_pat = (self.p("pattern", "") or "").strip()
        patterns = [p.strip().lower() for p in raw_pat.split(",") if p.strip()]
        include = self.p("include", "files")
        recursive = bool(self.p("recursive", False))
        hidden = bool(self.p("include_hidden", False))
        sort = self.p("sort", "name")
        output_as = self.p("output_as", "items")
        field = (self.p("output_field", "files") or "files").strip() or "files"
        if_missing = self.p("if_missing", "error")
        try:
            limit = int(self.p("limit", 0) or 0)
        except (TypeError, ValueError):
            limit = 0

        out = []
        for it in (items or [{"json": {}}]):
            j = dict(it.get("json", {})) if isinstance(it.get("json", {}), dict) else {}

            path = self._resolve_path(self.p("path", ""), j)
            if not path:
                j["error"] = "Read Folder: no path given"
                out.append({"json": j})
                continue

            if not os.path.isdir(path):
                if os.path.exists(path):
                    j["error"] = f"Read Folder: '{path}' is a file, not a folder"
                    out.append({"json": j})
                    continue
                if if_missing == "skip":
                    continue
                if if_missing == "empty":
                    j["folder_path"] = path
                    j["folder_exists"] = False
                    j["file_count"] = 0
                    if output_as == "list":
                        j[field] = []
                    out.append({"json": j})
                    continue
                j["error"] = f"Read Folder: '{path}' does not exist"
                out.append({"json": j})
                continue

            try:
                entries = []
                for full in self._scan(path, patterns, include, recursive, hidden):
                    try:
                        entries.append(self._entry(full, path))
                    except OSError:
                        # vanished between listing and stat, or a dead link
                        continue

                if sort == "newest":
                    entries.sort(key=lambda e: e["_mtime"], reverse=True)
                elif sort == "oldest":
                    entries.sort(key=lambda e: e["_mtime"])
                elif sort == "size":
                    entries.sort(key=lambda e: e["size"], reverse=True)
                else:
                    entries.sort(key=lambda e: e["relative_path"].lower())

                if limit > 0:
                    entries = entries[:limit]
                for e in entries:
                    e.pop("_mtime", None)
            except Exception as e:
                j["error"] = f"Read Folder failed: {type(e).__name__}: {e}"
                out.append({"json": j})
                continue

            if output_as == "list":
                j["folder_path"] = path
                j["folder_exists"] = True
                j["file_count"] = len(entries)
                j[field] = entries
                out.append({"json": j})
            else:
                # one item per file; the incoming fields ride along so
                # nothing upstream gets lost, same as Split Out
                for e in entries:
                    row = dict(j)
                    row.update(e)
                    row["folder_path"] = path
                    out.append({"json": row})
        return out
