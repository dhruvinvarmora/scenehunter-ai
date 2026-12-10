"""Search YouTube by title text and download the top matching video to data/downloads/."""

import argparse
import sys

from src.config import settings
from src.video.downloader import search_and_download_text


def main() -> None:
    """Search YouTube for a title and download the top match as MP4."""
    parser = argparse.ArgumentParser(
        description="Search YouTube by text and download video to data/downloads/."
    )
    parser.add_argument(
        "query",
        nargs="*",
        help="Video title or search text (prompted if omitted)",
    )
    args = parser.parse_args()

    settings.ensure_dirs()

    query = " ".join(args.query).strip() or input("Enter video title to search: ").strip()
    if not query:
        print("Error: No title given.", file=sys.stderr)
        sys.exit(1)

    video_path, meta = search_and_download_text(query)
    print(f"Title  : {meta.get('title', video_path.stem)}")
    print(f"Channel: {meta.get('channel', 'YouTube')}")
    print(f"Video  : {video_path}")


if __name__ == "__main__":
    main()
