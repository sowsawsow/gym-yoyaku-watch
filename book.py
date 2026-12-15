# 佐賀市 公共施設予約システムで、指定した体育館の枠を予約する（先着）。
#   python book.py --facility 諸富 --date 2027-01-09 --men 1/2面 --start 18:00 --end 20:00 [--dry-run]
#   facility: 市立 / 勤労者 / 諸富
#   men: 「全面」「1/2面」（空いている半面を選ぶ）「1/2面A」のように面まで指定も可
#   start〜end の枠を全部取る（例 18:00〜20:00 なら、その間の枠すべて）。1つでも空いていなければ予約しない。
# 入力内容：使用目的＝ミニバスケットボール、催し物名＝神野男子ミニバスケットボールクラブ　練習、
#           料金区分＝通常利用（高校以下）、利用人数＝20（欄がある施設だけ）
# --dry-run は「内容確認」の画面まで進めて止める（申込は押さない）。
# 環境変数：SAGA_ID / SAGA_PW（無ければこのPCの資格情報マネージャー saga-yoyaku）、LINE_BOT_TOKEN / LINE_TO（結果の連絡）
import argparse, datetime as dt, io, json, os, re, sys, urllib.request, unicodedata
from playwright.sync_api import sync_playwright

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
TOP = 'https://yoyaku.city.saga.lg.jp/web/'
FACILITY = {'市立': ('佐賀市立体育館', '競技場'), '勤労者': ('佐賀勤労者体育センター', '競技場'),
            '諸富': ('佐賀市立諸富文化体育館', 'アリーナ')}
PURPOSE = 'ミニバスケットボール'
EVENT = '神野男子ミニバスケットボールクラブ　練習'
FEE = '通常利用（高校以下）'
PEOPLE = '20'
WD = '月火水木金土日'


def nfkc(s):
    return unicodedata.normalize('NFKC', s).replace(' ', '')


def go(pg, sel):
    pg.evaluate("window.__oldpage = 1")
    pg.click(sel)
    try:
        pg.wait_for_function("!window.__oldpage", timeout=8000)
    except Exception:
        pass
    pg.wait_for_load_state('networkidle')


def creds():
    uid, pw = os.environ.get('SAGA_ID'), os.environ.get('SAGA_PW')
    if not (uid and pw):
        import keyring
        uid, pw = keyring.get_password('saga-yoyaku', 'id'), keyring.get_password('saga-yoyaku', 'password')
    if not (uid and pw):
        raise RuntimeError('予約システムのIDとパスワードが設定されていません')
    return uid, pw


def local_line_settings():
    """このPCで動かすとき用：トークンは当番表GASの設定ファイルから、送り先は江本さんのLINE"""
    try:
        src = open('D:/Claude/当番表_GAS/config.gs', encoding='utf-8').read()
        tok = re.search(r"LINE_CHANNEL_TOKEN:\s*'([^']+)'", src).group(1)
        site = open('D:/Claude/kouno-mbc-site/wrangler.toml', encoding='utf-8').read()
        to = re.search(r'ADMIN_LINE_IDS = "(U[0-9a-f]+)', site).group(1)   # 江本さんのLINE（サイトの管理者）
        return tok, to
    except Exception:
        return None, None


def push_line(text):
    token, to = os.environ.get('LINE_BOT_TOKEN'), os.environ.get('LINE_TO')
    if not token or not to:
        token, to = local_line_settings()
    print('---- LINE ----\n' + text)
    if not token or not to:
        return
    body = json.dumps({'to': to, 'messages': [{'type': 'text', 'text': text[:4900]}]}).encode()
    req = urllib.request.Request('https://api.line.me/v2/bot/message/push', data=body,
                                 headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
    urllib.request.urlopen(req, timeout=30).read()


class Fail(Exception):
    pass


def book(a):
    fac, room = FACILITY[a.facility]
    day = dt.date.fromisoformat(a.date)
    want_men = nfkc(a.men)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={'width': 1280, 'height': 900}, locale='ja-JP')
        pg.set_default_timeout(60000)
        # 1) ログイン
        pg.goto(TOP, wait_until='domcontentloaded')
        go(pg, '#rbtnLogin')
        uid, pw = creds()
        pg.fill('#txtID', uid); pg.fill('#txtPass', pw)
        go(pg, '#ucPCFooter_btnForward')
        if 'Login' in pg.url:
            raise Fail('ログインできませんでした（IDかパスワードを確認してください）')
        # 2) 施設を選ぶ
        go(pg, '#rbtnYoyaku')
        for _ in range(8):
            el = pg.query_selector(f'input[id$="_chkShisetsu"][value="{fac}"]')
            if el:
                go(pg, '#' + el.get_attribute('id')); break
            go(pg, '#btnNextPage')
        else:
            raise Fail(f'{fac} が一覧に見つかりません')
        go(pg, '#ucPCFooter_btnForward')
        # 3) 日付（その日だけ・全日）
        pg.fill('#txtYear', str(day.year)); pg.fill('#txtMonth', str(day.month)); pg.fill('#txtDay', str(day.day))
        go(pg, '#rbtnDay')
        go(pg, '#ucPCFooter_btnForward')
        cell = pg.query_selector(f'a[id$="_b{day:%Y%m%d}"]')
        row_ok = False
        for tr in pg.query_selector_all('table[id$="_dgTable"] tr'):
            td = tr.query_selector('td')
            if td and td.inner_text().strip().startswith(room):
                cell = tr.query_selector(f'a[id$="_b{day:%Y%m%d}"]'); row_ok = True; break
        if not row_ok or not cell:
            raise Fail(f'{fac} の{room}が、その日の表に見つかりません（申込期間外の可能性）')
        sym = cell.inner_text().strip()
        if sym not in ('○', '△'):
            raise Fail(f'その日は空きがありません（表示：{sym}）')
        go(pg, '#' + cell.get_attribute('id'))
        go(pg, '#ucPCFooter_btnForward')
        # 4) 時間帯：指定の面で start〜end の枠を全部選ぶ
        rows = {}
        times = []
        for tbl in pg.query_selector_all('table'):
            if tbl.query_selector('table'):
                continue
            trs = tbl.query_selector_all('tr')
            if not trs:
                continue
            head = [c.inner_text().strip().replace('\n', '') for c in trs[0].query_selector_all('td,th')]
            if not head or '年' not in head[0]:
                continue
            times = []
            for h in head[2:]:
                t = re.findall(r'(\d{1,2}:\d{2})', h)
                times.append((t[0].zfill(5), t[1].zfill(5)) if len(t) == 2 else None)
            for tr in trs[1:]:
                tds = tr.query_selector_all('td')
                if len(tds) < 3:
                    continue
                rows[tds[0].inner_text().strip()] = tds[2:]
        start, end = a.start.zfill(5), a.end.zfill(5)
        idx = [i for i, tm in enumerate(times) if tm and tm[0] >= start and tm[1] <= end]
        if not idx or times[idx[0]][0] != start or times[idx[-1]][1] != end:
            raise Fail(f'{start}〜{end} が枠の区切りと合いません（枠：' + '、'.join(f'{t[0]}〜{t[1]}' for t in times if t) + '）')
        def free(tds):
            return all(tds[i].query_selector('a') and tds[i].inner_text().strip() == '○' for i in idx)
        cand = [m for m in rows if nfkc(m).startswith(want_men) or nfkc(m) == want_men]
        pick = next((m for m in cand if free(rows[m])), None)
        if not pick:
            raise Fail(f'{a.men} で {start}〜{end} がすべて空いている面がありません（' + ('、'.join(cand) or '該当の面なし') + '）')
        for i in idx:
            go(pg, '#' + rows[pick][i].query_selector('a').get_attribute('id'))
            # 押すと表が作り直されるので、選び直しのために取り直す
            for tbl in pg.query_selector_all('table'):
                if tbl.query_selector('table'):
                    continue
                for tr in tbl.query_selector_all('tr')[1:]:
                    tds = tr.query_selector_all('td')
                    if len(tds) >= 3 and tds[0].inner_text().strip() == pick:
                        rows[pick] = tds[2:]
        if not all('選択' in rows[pick][i].inner_text() for i in idx):
            raise Fail('枠の選択がうまくいきませんでした')
        go(pg, '#ucPCFooter_btnForward')
        # 5) 詳細申請
        if 'ShousaiShinsei' not in pg.url:
            raise Fail('詳細申請の画面に進めませんでした：' + pg.inner_text('body')[:200])
        for el in pg.query_selector_all('input[type=text]'):
            near = el.evaluate("e => (e.closest('tr') || e.parentElement).innerText")
            if '人数' in near and not el.input_value():
                el.fill(PEOPLE)
        btn = next((e for e in pg.query_selector_all('input[id$="_orbPurpose"]') if (e.get_attribute('value') or '').endswith('.' + PURPOSE)), None)
        if btn:
            go(pg, '#' + btn.get_attribute('id'))
        else:
            go(pg, '#orbOther'); pg.fill('#txtOther', PURPOSE)
        pg.fill('#txtYykShousai', EVENT)
        for e in pg.query_selector_all('input[id$="_rbtnSelect"]'):
            if e.get_attribute('value') == FEE:
                go(pg, '#' + e.get_attribute('id'))
        go(pg, '#ucPCFooter_btnForward')
        # 「他の申込にも同じ内容を…」が出たら「はい」
        yes = pg.query_selector('input[type=submit][value="はい"]')
        if yes and yes.is_visible():
            go(pg, '#' + yes.get_attribute('id'))
            go(pg, '#ucPCFooter_btnForward')
        body = pg.inner_text('body')
        if '内容確認' not in pg.title() and '申込内容の確認' not in body:
            raise Fail('内容確認の画面に進めませんでした：' + re.sub(r'\s+', ' ', body)[:300])
        summary = f"{day.month}/{day.day}（{WD[day.weekday()]}）{fac} {room} {pick} {start}〜{end}"
        if a.dry_run:
            pg.screenshot(path='confirm.png', full_page=True)
            return f'（試し運転：申込は押していません）\n{summary}\n内容確認まで進めました。'
        # 6) 申込
        go(pg, '#ucPCFooter_btnForward')
        body = pg.inner_text('body')
        if '完了' not in pg.title() and '完了' not in body:
            pg.screenshot(path='after_submit.png', full_page=True)
            raise Fail('申込のあと、完了の画面を確認できませんでした。予約内容の確認画面で確かめてください。')
        return f'{summary}\n予約が完了しました。'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--facility', required=True, choices=FACILITY.keys())
    ap.add_argument('--date', required=True)
    ap.add_argument('--men', default='1/2面')
    ap.add_argument('--start', required=True)
    ap.add_argument('--end', required=True)
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    try:
        msg = book(a)
        push_line('✅ 体育館の予約\n' + msg)
    except Fail as e:
        push_line(f'⚠️ 体育館の予約ができませんでした\n{a.date} {a.facility} {a.men} {a.start}〜{a.end}\n理由：{e}')
        sys.exit(1)
    except Exception as e:
        push_line(f'⚠️ 体育館の予約でエラーが起きました\n{a.date} {a.facility} {a.men} {a.start}〜{a.end}\n{type(e).__name__}: {str(e)[:200]}')
        raise


if __name__ == '__main__':
    main()
