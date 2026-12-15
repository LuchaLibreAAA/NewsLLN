from apscheduler.schedulers.blocking import BlockingScheduler

from app.pipeline import run_pipeline


def start_scheduler() -> None:
    """Run the pipeline once at startup and schedule it every 30 minutes."""
    run_pipeline()
    scheduler = BlockingScheduler()
    scheduler.add_job(
        run_pipeline,
        trigger="interval",
        minutes=30,
        max_instances=1,
    )
    scheduler.start()


if __name__ == "__main__":
    start_scheduler()
