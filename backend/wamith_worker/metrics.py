"""Linux process samples. Cumulative CPU seconds are distinct from shared host load."""

import os
import time
import resource
from pathlib import Path


def sample(child=None):
    usage = resource.getrusage(resource.RUSAGE_SELF)
    cpu = usage.ru_utime + usage.ru_stime
    rss = None
    try:

        def memory(pid):
            return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf(
                "SC_PAGE_SIZE"
            )

        rss = memory("self")
        if child:
            fields = Path(f"/proc/{child}/stat").read_text().rsplit(")", 1)[1].split()
            cpu += (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
            rss += memory(child)
    except (OSError, ValueError, IndexError):
        pass
    return dict(
        pid=os.getpid(), rss=rss, cpu_seconds=round(cpu, 3), measured=time.time()
    )
