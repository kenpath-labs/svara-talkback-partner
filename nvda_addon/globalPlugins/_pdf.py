"""Finds the text in Chrome's PDF viewer. Covered by the GNU General Public License, like NVDA itself.

The viewer is a web page: a toolbar with about fifteen buttons, small pictures of the pages, and then the PDF itself.
"""
from itertools import islice

VIEWER_DEPTH = 5      # page > body > iframe > page > pdf-viewer


def tag(obj):
	return getattr(obj, "IA2Attributes", {}).get("tag")


def following(obj, step):
	while obj:
		yield obj
		obj = getattr(obj, step)


def viewer(root):
	"""The PDF viewer in the web page root, or None on any other page."""
	return next((o for o in islice(following(root, "firstChild"), VIEWER_DEPTH) if tag(o) == "pdf-viewer"), None)


def firstPage(root):
	"""The first page of the PDF in the web page root, or None when it is another kind of page or the PDF is not loaded yet."""
	todo = [found] if (found := viewer(root)) else []
	while todo:
		obj = todo.pop()      # the last one first: the PDF comes after the toolbar
		if obj.role.name == "DOCUMENT" and not tag(obj):
			return next((o for o in following(obj.firstChild, "next") if o.name), None)      # before the pages is a message without a name
		todo.extend(obj.children)
	return None
