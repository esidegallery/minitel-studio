"""Allow ``python -m minitel_studio`` as an alias for the ``mts`` command."""

import sys

from minitel_studio.cli import main

if __name__ == "__main__":
    sys.exit(main())
