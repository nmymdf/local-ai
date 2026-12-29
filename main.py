import sys
if len(sys.argv) == 3 and sys.argv[1] == "--speak":
    from butler.speak import main
    sys.exit(main(sys.argv[2]))
from butler.ui.app import main
sys.exit(main())
