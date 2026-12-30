"""收信員。--serve：聽小管家的四個指令；--setup：連接信箱的視窗。"""
import sys
from butler import stay
from mailman import onlyhost
onlyhost.install()
stay.quiet()
if len(sys.argv) == 3 and sys.argv[1] == "--serve":
    from butler.speak import _pipes
    from mailman.serve import serve
    serve(*_pipes(), sys.argv[2])
elif len(sys.argv) == 3 and sys.argv[1] == "--setup":
    from mailman.setup import run
    sys.exit(run(sys.argv[2]))
