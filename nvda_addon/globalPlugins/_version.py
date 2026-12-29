"""Notices when the app was not rebuilt after its source changed. Covered by the GNU General Public License, like NVDA itself.

The app holds a copy of the add-on, while the voice runs from the source folder, so the two could stop matching.
"""
from pathlib import Path

WARNING = "Svara TalkBack was changed but not rebuilt. Some things may not work. Close it, build it again, and open it."


def outdated(installed, source):
	"""Names of add-on files that differ from the source. Empty when they match, or when the source is not on this computer."""
	installed, source = Path(installed), Path(source)
	if not source.is_dir():
		return []

	def files(folder):
		return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*.py")}
	here, there = files(installed), files(source)
	return sorted(name for name in here.keys() | there.keys() if here.get(name) != there.get(name))
