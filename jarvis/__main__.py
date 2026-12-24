import os
import sys

from . import release, supervisor

release.get_ready()

if os.environ.pop(supervisor.KEPT, None):  # started by the supervisor, so this is Jarvis himself
    supervisor.kept = True
    supervisor.returning = bool(os.environ.pop(supervisor.RETURNING, None))
    from .main import main

    main()
else:
    sys.exit(supervisor.main())
