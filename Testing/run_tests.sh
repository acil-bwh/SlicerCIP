#!/bin/sh
# Run the self tests of the scripted modules in an installed Slicer. See run_tests.py
exec python3 "$(dirname "$0")/run_tests.py" "$@"
