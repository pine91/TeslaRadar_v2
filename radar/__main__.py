import asyncio
from radar.workflow import run_daily

if __name__ == "__main__":
    print(asyncio.run(run_daily())["path"])
