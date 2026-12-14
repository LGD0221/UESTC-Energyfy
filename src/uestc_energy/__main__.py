import sys

if len(sys.argv) > 1 and sys.argv[1] in {"check", "run", "login", "notify", "web", "dev", "schedule", "help", "-h", "--help"}:
    from .runtime.cli import main

    sys.exit(main(sys.argv))

from .runtime.app import main

sys.exit(main())
