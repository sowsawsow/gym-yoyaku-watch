# 決めた日にちの体育館を、優先順にまとめて予約する。1時間おきに動かす前提（GitHub Actions の book_many.yml）。
#   py -3 book_many.py [--dry-run]
# ・1日ずつ TRIES の順番で試し、取れたらその日は booked.json に記録して、次からは試さない。
# ・申込の締切（利用日の3日前）を過ぎた日は試さない。
# ・結果は毎回、スプレッドシート「体育館予約の記録」に1行残す（当番表GASの gym_log.gs 経由）。LINEは送らない（送信数がかかるため）。
import argparse, datetime as dt, json, os, urllib.request
import jpholiday
import book as bk

HERE = os.path.dirname(os.path.abspath(__file__))
BOOKED = os.path.join(HERE, 'booked.json')
FACILITY_ORDER = ['諸富', '勤労者', '市立']
DATES = ['2027-01-05', '2027-01-06', '2027-01-07', '2027-01-08', '2027-01-09',
         '2027-01-11']                                       # 1/10（日）は取らない。1/12（火）は休館
# 平日：17:30〜19:30 のうち続けて90分以上。土日祝：9:00〜12:00、だめなら 12:00〜17:00 の中で続けて3時間。
WEEKDAY = [('17:30', '19:30', 90)]
HOLIDAY = [('09:00', '12:00', 180), ('12:00', '17:00', 180)]
WD = '月火水木金土日'


def log_sheet(result, got, detail):
    # GitHub では Secrets（GASLOG_URL / GASLOG_KEY）、このPCでは資格情報マネージャーから読む（公開しない）
    key, url = os.environ.get('GASLOG_KEY'), os.environ.get('GASLOG_URL')
    if not (key and url):
        import keyring
        key = keyring.get_password('saga-yoyaku', 'gaslog_key')
        url = keyring.get_password('saga-yoyaku', 'gaslog_url')
    if not (key and url):
        print('記録先が設定されていません'); return
    body = json.dumps({'gymlog': 1, 'key': key, 'result': result, 'got': got, 'detail': detail}).encode()
    req = urllib.request.Request(url, data=body, headers={'Content-Type': 'text/plain'})
    try:
        out = urllib.request.urlopen(req, timeout=60).read().decode('utf-8', 'replace')
        print('記録:', out[:200])
    except Exception as e:
        print('記録に失敗:', e)


def tries(day):
    plans = HOLIDAY if day.weekday() >= 5 or jpholiday.is_holiday(day) else WEEKDAY
    return [(f, s, e, mn) for (s, e, mn) in plans for f in FACILITY_ORDER]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    booked = json.load(open(BOOKED, encoding='utf-8')) if os.path.exists(BOOKED) else {}
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    got, errors, detail = [], [], []
    for date in DATES:
        day = dt.date.fromisoformat(date)
        head = f'{day.month}/{day.day}（{WD[day.weekday()]}）'
        if date in booked:
            print(head, '取得済み：', booked[date]); continue
        if (day - today).days < 3:
            print(head, '申込の締切を過ぎました'); continue
        for fac, s, e, mn in tries(day):
            args = argparse.Namespace(facility=fac, date=date, men='1/2面', start=s, end=e,
                                      min_minutes=mn, quarter=True, dry_run=a.dry_run)
            try:
                msg = bk.book(args)
                desc = msg.splitlines()[-2] if a.dry_run else msg.splitlines()[0]
                print(head, '✅', desc)
                if not a.dry_run:
                    booked[date] = desc
                    json.dump(booked, open(BOOKED, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                got.append(desc)
                break
            except bk.Fail as ex:
                print(head, fac, s, e, '→', ex)
                detail.append(f'{head}{fac} {s}-{e}：{ex}')
            except Exception as ex:
                print(head, fac, s, e, '→ エラー', ex)
                errors.append(f'{head}{fac}: {type(ex).__name__} {str(ex)[:80]}')
                detail.append(f'{head}{fac} {s}-{e}：エラー {type(ex).__name__} {str(ex)[:80]}')
    rest = [d for d in DATES if d not in booked and (dt.date.fromisoformat(d) - today).days >= 3]
    result = '取れた' if got else ('エラー' if errors else '空きなし')
    if a.dry_run:
        result = '（試し）' + result
    rest_txt = '、'.join(f'{dt.date.fromisoformat(d).month}/{dt.date.fromisoformat(d).day}' for d in rest)
    log_sheet(result, '\n'.join(got), ('まだの日：' + rest_txt + '\n' if rest else '') + '\n'.join(detail))
    print('取得済み', len(booked), '件／まだ', len(rest), '日')


if __name__ == '__main__':
    main()
