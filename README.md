# gym-yoyaku-watch

佐賀市 公共施設予約システムで、体育館（佐賀市立体育館・佐賀勤労者体育センター・佐賀市立諸富文化体育館）の
空きを見張り、空きが出たらLINEで知らせる。予約はしない（知らせるだけ）。

- 知らせる枠：平日 16:00〜20:30、土日祝 9:00〜20:30 のあいだの枠。全面と1/2面だけ。
- 動く時間：日本時間 7:00〜22:00 の毎時（GitHub Actions）。
- 秘密の設定（Settings → Secrets and variables → Actions）：`LINE_BOT_TOKEN`、`LINE_TO`。
