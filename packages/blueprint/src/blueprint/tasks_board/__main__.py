"""`python -m blueprint.tasks_board`: serve the tasks board (the `tasks` recipe runs this)."""

import sys

from blueprint.tasks_board.board import main

sys.exit(main())
