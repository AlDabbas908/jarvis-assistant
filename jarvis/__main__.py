import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")  # before numpy: it sets aside 32 MB for each thread, and nothing here is quicker with more

from . import release, supervisor

release.get_ready()

if by := os.environ.pop(supervisor.KEPT, None):  # started by the supervisor, so this is Jarvis himself
    supervisor.kept, supervisor.restarts, supervisor.rests, supervisor.fixes = True, by != "1", by not in ("1", "2"), by not in ("1", "2", "3")
    supervisor.returning = bool(os.environ.pop(supervisor.RETURNING, None))
    supervisor.fell, supervisor.with_computer = (bool(os.environ.pop(k, None)) for k in (supervisor.FELL, supervisor.WITH_COMPUTER))
    from .main import main

    main()
else:
    sys.exit(supervisor.main())
