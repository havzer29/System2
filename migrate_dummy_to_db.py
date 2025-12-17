"""
Migration script - Clean up dummy news and prepare for real news database.

This script:
1. Deletes all dummy news from the SQLite database
2. Removes dummy news impact CSV files (optional backup)
3. Prepares the system for real news from NewsAPI
"""

import logging
import glob
import shutil
from pathlib import Path
from datetime import datetime

# Import news storage
try:
    from news_storage import delete_dummy_news, init_schema, get_article_count
except ImportError:
    print("Error: news_storage.py not found. Make sure it's in the same directory.")
    exit(1)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)


def backup_csv_files():
    """Backup existing impact CSV files before cleanup."""
    backup_dir = Path("data/impact_backup") / datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir.mkdir(parents=True, exist_ok=True)
    
    csv_files = glob.glob("data/impact/impact_*_expanded.csv")
    
    if not csv_files:
        log.info("No impact CSV files found to backup")
        return None
    
    for csv_path in csv_files:
        src = Path(csv_path)
        dst = backup_dir / src.name
        shutil.copy2(src, dst)
        log.info(f"Backed up: {src.name}")
    
    log.info(f"✓ Backed up {len(csv_files)} CSV files to: {backup_dir}")
    return backup_dir


def cleanup_dummy_news_from_db():
    """Remove all dummy news from database."""
    log.info("="*70)
    log.info("Cleaning up dummy news from database...")
    log.info("="*70)
    
    # Initialize schema
    init_schema()
    
    # Get count before
    before_count = get_article_count()
    log.info(f"Articles in database before cleanup: {before_count}")
    
    if before_count == 0:
        log.info("Database is empty - nothing to clean")
        return 0
    
    # Delete dummy news
    deleted_count = delete_dummy_news()
    
    # Get count after
    after_count = get_article_count()
    log.info(f"Articles in database after cleanup: {after_count}")
    log.info(f"✓ Deleted {deleted_count} dummy news articles")
    
    return deleted_count


def cleanup_csv_files(backup_first=True):
    """Remove dummy news CSV files."""
    log.info("\n" + "="*70)
    log.info("Cleaning up impact CSV files...")
    log.info("="*70)
    
    # Backup first
    backup_dir = None
    if backup_first:
        backup_dir = backup_csv_files()
    
    csv_files = glob.glob("data/impact/impact_*_expanded.csv")
    
    if not csv_files:
        log.info("No impact CSV files found")
        return 0
    
    deleted_count = 0
    for csv_path in csv_files:
        try:
            Path(csv_path).unlink()
            log.info(f"Deleted: {csv_path}")
            deleted_count += 1
        except Exception as e:
            log.error(f"Error deleting {csv_path}: {e}")
    
    log.info(f"✓ Deleted {deleted_count} impact CSV files")
    
    if backup_dir:
        log.info(f"  (Backups saved in: {backup_dir})")
    
    return deleted_count


def main():
    log.info("\n" + "="*70)
    log.info("DUMMY NEWS CLEANUP & MIGRATION SCRIPT")
    log.info("="*70)
    log.info("\nThis script will:")
    log.info("  1. Remove all 'Dummy News' from the SQLite database")
    log.info("  2. Backup and remove existing impact CSV files")
    log.info("  3. Prepare the system for real news from NewsAPI\n")
    
    response = input("Do you want to proceed? (yes/no): ")
    
    if response.lower() not in ["yes", "y"]:
        log.info("Cleanup cancelled.")
        return
    
    # Step 1: Clean database
    db_deleted = cleanup_dummy_news_from_db()
    
    # Step 2: Clean CSV files (with backup)
    csv_deleted = cleanup_csv_files(backup_first=True)
    
    # Summary
    log.info("\n" + "="*70)
    log.info("CLEANUP COMPLETE!")
    log.info("="*70)
    log.info(f"  - Removed {db_deleted} dummy articles from database")
    log.info(f"  - Removed {csv_deleted} impact CSV files (backed up)")
    log.info("\n" + "="*70)
    log.info("NEXT STEPS:")
    log.info("="*70)
    log.info("1. Make sure you have a NewsAPI key in your .env file:")
    log.info("   NEWSAPI_KEY=your_api_key_here")
    log.info("")
    log.info("2. Run the data population script:")
    log.info("   python populate_data.py")
    log.info("")
    log.info("   This will:")
    log.info("   - Fetch real news from NewsAPI")
    log.info("   - Store in SQLite database (with deduplication)")
    log.info("   - Generate impact CSVs from database")
    log.info("   - Train models")
    log.info("   - Generate signals")
    log.info("")
    log.info("3. Start the server:")
    log.info("   python unified_system.py --mode server --port 3000")
    log.info("="*70 + "\n")


if __name__ == "__main__":
    main()
