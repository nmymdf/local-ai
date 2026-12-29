import sys
if len(sys.argv) == 3 and sys.argv[1] == "--speak":
    from butler.speak import main
    sys.exit(main(sys.argv[2]))
if sys.argv[1:] == ["--read"]:
    from butler.inside import worker
    from butler.speak import _pipes
    sys.exit(worker(*_pipes()))
if sys.argv[1:] == ["--look"]:
    from butler.eyes import worker
    from butler.speak import _pipes
    sys.exit(worker(*_pipes()))
from butler.ui.app import main
sys.exit(main())
