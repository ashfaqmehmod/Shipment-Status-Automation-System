"""Background worker entrypoint launching the APScheduler job runner."""

from app.worker.scheduler import start_scheduler

if __name__ == "__main__":
    start_scheduler()
