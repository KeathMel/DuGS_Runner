"""
Move File — move or rename a file (or a folder) on disk.

'to' can be a full new path or an existing folder. If it's a folder, the
file keeps its name and lands inside it. Missing parent folders for the
destination are made when 'make_dirs' is on.

If something is already at the destination, 'if_exists' decides:
  error     : stop and say so (default, nothing gets lost)
  overwrite : replace it
  rename    : keep both, the moved one becomes name_1.ext, name_2.ext, ...
  skip      : leave both alone and drop this item

SETTINGS
========
source    : what to move
target    : where it goes (new path, or a folder to drop it into)
make_dirs : create missing destination folders
if_exists : error | overwrite | rename | skip
copy      : copy instead of move, the source stays
"""
import os
import shutil
import sys

from node_base import Node

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class FileMoveNode(Node):
    TYPE = "file.move"
    TITLE = "Move File"
    CATEGORY = "action"
    INPUTS = 1
    OUTPUTS = 1
    PARAMS = [
        {"key": "source", "label": "From", "type": "text", "default": "",
         "desc": "The file to move. ~ works. Expressions allowed.",
         "example": "{{ $json.file_path }}"},

        {"key": "target", "label": "To", "type": "text", "default": "",
         "desc": "A new full path, or an existing folder to drop it into "
                 "(the name stays the same). End with / to mean a folder.",
         "example": "~/screens/done/"},

        {"key": "make_dirs", "label": "Make missing folders", "type": "bool",
         "default": True,
         "desc": "Create the destination folders if they aren't there yet."},

        {"key": "if_exists", "label": "If target exists", "type": "select",
         "default": "error", "options": ["error", "overwrite", "rename", "skip"],
         "desc": "error = stop. overwrite = replace it. "
                 "rename = keep both (name_1.ext). skip = drop this item."},

        {"key": "copy", "label": "Copy instead of move", "type": "bool",
         "default": False,
         "desc": "On: the source stays where it is and a copy is made."},
    ]

    def _resolve(self, raw, j):
        p = self.rexpr(raw, j)
        if p is None:
            return "", False
        p = str(p).strip()
        if not p:
            return "", False
        trailing = p.endswith("/")
        return os.path.abspath(os.path.expanduser(os.path.expandvars(p))), trailing

    @staticmethod
    def _free_name(path):
        base, ext = os.path.splitext(path)
        n = 1
        while os.path.exists(f"{base}_{n}{ext}"):
            n += 1
        return f"{base}_{n}{ext}"

    def run(self, items):
        make_dirs = bool(self.p("make_dirs", True))
        if_exists = self.p("if_exists", "error")
        copy = bool(self.p("copy", False))
        label = "Copy File" if copy else "Move File"

        out = []
        for it in (items or [{"json": {}}]):
            j = dict(it.get("json", {})) if isinstance(it.get("json", {}), dict) else {}

            src, _ = self._resolve(self.p("source", ""), j)
            dst, as_dir = self._resolve(self.p("target", ""), j)
            if not src or not dst:
                j["error"] = f"{label}: need both From and To"
                out.append({"json": j})
                continue
            if not os.path.exists(src):
                j["error"] = f"{label}: '{src}' does not exist"
                out.append({"json": j})
                continue

            # existing folder, or a path written with a trailing /, means
            # "put it inside", keeping the name
            if as_dir or os.path.isdir(dst):
                dst = os.path.join(dst, os.path.basename(src))

            if os.path.abspath(src) == os.path.abspath(dst):
                j["error"] = f"{label}: From and To are the same path"
                out.append({"json": j})
                continue

            if os.path.exists(dst):
                if if_exists == "skip":
                    continue
                if if_exists == "rename":
                    dst = self._free_name(dst)
                elif if_exists == "error":
                    j["error"] = f"{label}: '{dst}' already exists"
                    out.append({"json": j})
                    continue
                # overwrite falls through

            try:
                parent = os.path.dirname(dst)
                if parent and not os.path.isdir(parent):
                    if not make_dirs:
                        j["error"] = f"{label}: folder '{parent}' does not exist"
                        out.append({"json": j})
                        continue
                    os.makedirs(parent, exist_ok=True)

                if os.path.exists(dst) and if_exists == "overwrite":
                    if os.path.isdir(dst) and not os.path.islink(dst):
                        shutil.rmtree(dst)
                    else:
                        os.remove(dst)

                if copy:
                    if os.path.isdir(src):
                        shutil.copytree(src, dst)
                    else:
                        shutil.copy2(src, dst)
                else:
                    shutil.move(src, dst)

                j["from_path"] = src
                j["file_path"] = dst
                j["file_name"] = os.path.basename(dst)
                j["moved"] = not copy
                j["copied"] = copy
            except Exception as e:
                j["error"] = f"{label} failed: {type(e).__name__}: {e}"
            out.append({"json": j})
        return out
