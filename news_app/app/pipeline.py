from app.cache import bump_feed_version
from app.cluster import cluster_articles
from app.db import init_db
from app.ingest import ingest_all
from app.summarize import summarize_articles, summarize_stories
from app.web import warm_feed_cache


def run_pipeline(article_limit: int | None = None) -> None:
    """Run all steps once, in order, and print counts."""
    init_db()
    ingested = ingest_all()
    print(f"Ingested {ingested} new articles.")
    summarized_articles = summarize_articles(limit=article_limit)
    print(f"Summarized {summarized_articles} articles.")
    new_stories = cluster_articles()
    print(f"Created {new_stories} new stories.")
    summarized_stories = summarize_stories()
    print(f"Summarized {summarized_stories} stories.")
    version = bump_feed_version()
    warmed = warm_feed_cache()
    print(f"Cache version {version}: warmed {warmed} feed pages in Redis.")


if __name__ == "__main__":
    run_pipeline()
