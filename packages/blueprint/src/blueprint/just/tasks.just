# The beads backlog as a live local web page (blueprint's tasks board): just tasks starts it once and opens the browser, just tasks-stop stops it.
# The board binds its own port: a number stable per worktree path, or the next free one when taken (never a fixed one), so worktrees do not collide.
# Needs bd on PATH; a worktree reaches the main checkout's database through BEADS_DIR. Pid in .cache/tasks-board.pid, url in .cache/tasks-board.url, log in .cache/tasks-board.log.
[group('tasks')]
[script]
tasks:
    mkdir -p .cache
    if [ -f .cache/tasks-board.pid ] && kill -0 "$(cat .cache/tasks-board.pid)" 2>/dev/null; then
        echo "tasks board already running"
    else
        rm -f .cache/tasks-board.url
        nohup uv run python -I -m blueprint.tasks_board > .cache/tasks-board.log 2>&1 &
        for _ in $(seq 1 100); do [ -s .cache/tasks-board.url ] && break; sleep 0.1; done
    fi
    [ -s .cache/tasks-board.url ] || { echo "tasks board did not start, see .cache/tasks-board.log"; exit 1; }
    url="$(cat .cache/tasks-board.url)"
    echo "$url"
    open "$url" 2>/dev/null || xdg-open "$url" 2>/dev/null || true

# Stops the tasks board that tasks started in this worktree.
[group('tasks')]
[script]
tasks-stop:
    if [ -f .cache/tasks-board.pid ]; then kill "$(cat .cache/tasks-board.pid)" 2>/dev/null || true; rm -f .cache/tasks-board.pid .cache/tasks-board.url; echo stopped; else echo "not running"; fi
