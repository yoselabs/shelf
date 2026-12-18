# The beads backlog as a live local web page (blueprint's tasks board): just tasks starts it once and opens the browser, just tasks-stop stops it.
# Needs bd on PATH; a worktree reaches the main checkout's database through BEADS_DIR. Pid in .cache/tasks-board.pid, log in .cache/tasks-board.log.
[arg('port', pattern='[0-9]+')]
[group('tasks')]
[script]
tasks port="3100":
    mkdir -p .cache
    if [ -f .cache/tasks-board.pid ] && kill -0 "$(cat .cache/tasks-board.pid)" 2>/dev/null; then
        echo "tasks board already running"
    else
        nohup uv run python -I -m blueprint.tasks_board --port '{{ port }}' > .cache/tasks-board.log 2>&1 &
        sleep 2
    fi
    echo "http://127.0.0.1:{{ port }}"
    open "http://127.0.0.1:{{ port }}" 2>/dev/null || xdg-open "http://127.0.0.1:{{ port }}" 2>/dev/null || true

# Stops the tasks board that tasks started.
[group('tasks')]
[script]
tasks-stop:
    if [ -f .cache/tasks-board.pid ]; then kill "$(cat .cache/tasks-board.pid)" 2>/dev/null || true; rm -f .cache/tasks-board.pid; echo stopped; else echo "not running"; fi
