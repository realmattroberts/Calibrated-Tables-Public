"""Double-click to run from source (no console window)."""
import sys

if "--wheel-hook" in sys.argv:          # the small mouse-wheel helper process (wheel.py)
    from calibrated_tables.wheel import hook_main
    sys.exit(hook_main(sys.argv))

from calibrated_tables.app import main

sys.exit(main())
