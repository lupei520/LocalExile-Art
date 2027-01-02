"""Entry point for module invocations and isolated Blender/UI child processes."""
if __name__ == '__main__':
    if __package__:
        from .cli import main
    else:
        from pathlib import Path
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from vfxbridge.cli import main
    raise SystemExit(main())
