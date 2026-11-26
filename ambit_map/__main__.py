"""`python -m ambit_map <repo>` -- the package's command-line entry point."""
import sys
from .cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))   # argv[1:]: the arguments after the program name
