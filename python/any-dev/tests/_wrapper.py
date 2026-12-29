import subprocess
import sys
from pathlib import Path

fd = int(sys.argv[1])
child = Path(__file__).parent / "_child_server.py"
sys.exit(subprocess.run([sys.executable, str(child), "serve", str(fd)], pass_fds=(fd,), check=False).returncode)
