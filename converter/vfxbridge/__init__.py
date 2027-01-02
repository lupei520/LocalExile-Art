"""LocalExile-Art conversion and offline review tools."""

# The repository owns releases. Git archive substitutes the corresponding revision.
_revision = "$Format:%h$"
__version__ = "source" if _revision.startswith("$") else _revision
