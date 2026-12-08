"""Entry point. Running this file puts lib/ (not the cwd) on sys.path, so a project's own
files can't shadow the once package."""
import os
import sys

if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "hook":
        try:
            from once import hooks
            hooks.run(sys.argv[2])
        except Exception:
            if os.environ.get("ONCE_DEBUG"):  # tests set this, so a broken hook fails loudly there
                import traceback
                traceback.print_exc()
            # otherwise: a hook never breaks the session
        sys.exit(0)
    from once import cli
    sys.exit(cli.main(sys.argv[1:]))
