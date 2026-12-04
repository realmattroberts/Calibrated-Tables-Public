import sys

if "--wheel-hook" in sys.argv:          # the small mouse-wheel helper process (wheel.py)
    from .wheel import hook_main
    sys.exit(hook_main(sys.argv))

from .app import main

sys.exit(main())
