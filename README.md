# gym-yoyaku-watch

佐賀市 公共施設予約システムで、体育館（佐賀市立体育館・佐賀勤労者体育センター・佐賀市立諸富文化体育館）を予約する。

- `book.py`：1件予約（施設・日付・面・時間を指定）。`--dry-run` で内容確認の画面まで進めて止める。
- `book_many.py`：決めた日にちを優先順にまとめて予約（先着受付の開始時に動かす用）。
- `.github/workflows/book.yml`：GitHub Actions から `book.py` を動かす（Secrets：`SAGA_ID`、`SAGA_PW`、`LINE_BOT_TOKEN`、`LINE_TO`）。

※ 空きの見張り（watch.py）は 2026-12-15 に廃止。
