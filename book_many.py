# 決めた日にちの体育館を、優先順にまとめて予約する（先着受付の開始時に動かす用）。
#   py -3 book_many.py [--dry-run]
# 1日ずつ、TRIES の順番で試し、取れたらその日は次の日へ。結果は最後にまとめてLINEで1通送る。
import argparse, datetime as dt, sys
import book as bk

FACILITY_ORDER = ['諸富', '勤労者', '市立']
MEN = '1/2面'
WEEKDAY_TIMES = [('17:30', '19:30')]
HOLIDAY_TIMES = [('09:00', '12:00'), ('13:00', '16:00')]   # 午前がどこも無理なら午後の3時間
DATES = ['2027-01-05', '2027-01-06', '2027-01-07', '2027-01-08', '2027-01-09',
         '2027-01-11', '2027-01-12']                         # 1/10（日）は取らない


def tries(date):
    d = dt.date.fromisoformat(date)
    import jpholiday
    times = HOLIDAY_TIMES if d.weekday() >= 5 or jpholiday.is_holiday(d) else WEEKDAY_TIMES
    return [(f, s, e) for (s, e) in times for f in FACILITY_ORDER]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    WD = '月火水木金土日'
    lines = ['🏀 体育館の予約' + ('（試し運転・申込なし）' if a.dry_run else '')]
    for date in DATES:
        d = dt.date.fromisoformat(date)
        head = f'{d.month}/{d.day}（{WD[d.weekday()]}）'
        done = None
        reasons = []
        for fac, s, e in tries(date):
            args = argparse.Namespace(facility=fac, date=date, men=MEN, start=s, end=e, dry_run=a.dry_run)
            try:
                bk.book(args)
                done = f'{bk.FACILITY[fac][0]} 半面 {s}〜{e}'
                break
            except Exception as ex:
                reasons.append(f'{fac}{s}: {str(ex)[:60]}')
                print(head, fac, s, e, '→', ex)
        lines.append(f'✅ {head} {done}' if done else f'❌ {head} 取れませんでした')
        print(lines[-1])
    lines += ['', '予約の確認：https://yoyaku.city.saga.lg.jp/web/ （2. 予約内容の確認・取消）']
    bk.push_line('\n'.join(lines))


if __name__ == '__main__':
    main()
