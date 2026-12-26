from unittest.mock import MagicMock, patch

import app.pipeline as pipeline
import app.scheduler as scheduler


def test_run_pipeline_executes_stages_in_order() -> None:
    """Verify run_pipeline invokes every pipeline stage in order and forwards article_limit."""
    call_order: list[str] = []

    def record(name: str, result: int = 1):
        def _fn(*args, **kwargs):
            call_order.append(name)
            return result

        return _fn

    with (
        patch.object(pipeline, "init_db", side_effect=record("init_db")) as mock_init,
        patch.object(pipeline, "ingest_all", side_effect=record("ingest_all", 4)),
        patch.object(pipeline, "summarize_articles", side_effect=record("summarize_articles", 3)) as mock_sum_art,
        patch.object(pipeline, "cluster_articles", side_effect=record("cluster_articles", 2)),
        patch.object(pipeline, "summarize_stories", side_effect=record("summarize_stories", 2)),
        patch.object(pipeline, "bump_feed_version", side_effect=record("bump_feed_version", 5)),
        patch.object(pipeline, "warm_feed_cache", side_effect=record("warm_feed_cache", 2)),
    ):
        pipeline.run_pipeline(article_limit=5)

    mock_init.assert_called_once_with()
    mock_sum_art.assert_called_once_with(limit=5)
    assert call_order == [
        "init_db",
        "ingest_all",
        "summarize_articles",
        "cluster_articles",
        "summarize_stories",
        "bump_feed_version",
        "warm_feed_cache",
    ]


def test_start_scheduler_runs_initial_pipeline_and_registers_interval_job() -> None:
    """Verify start_scheduler triggers one immediate run and registers the 30m interval job."""
    fake_scheduler = MagicMock()
    with (
        patch.object(scheduler, "run_pipeline") as mock_pipeline,
        patch.object(scheduler, "BlockingScheduler", return_value=fake_scheduler),
    ):
        scheduler.start_scheduler()

    mock_pipeline.assert_called_once_with()
    fake_scheduler.add_job.assert_called_once_with(
        mock_pipeline,
        trigger="interval",
        minutes=30,
        max_instances=1,
    )
    fake_scheduler.start.assert_called_once_with()
