import subprocess
import sys

try:
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import time; time.sleep(10)"
        ],
        capture_output=True,
        text=True,
        timeout=3
    )

    print(result.stdout)

except subprocess.TimeoutExpired:
    print("Time Limit Exceeded")