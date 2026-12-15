# 佐賀市 公共施設予約システムの空きを見張って、LINEで知らせる。
#   対象：佐賀市立体育館（競技場）／佐賀勤労者体育センター（競技場）／佐賀市立諸富文化体育館（アリーナ）
#   知らせる枠：平日 16:00〜20:30 のあいだの枠、土日祝 9:00〜20:30 のあいだの枠。全面と1/2面だけ（一部空きの△も含む）
#   一度知らせた空きは state.json に記録して、同じものは二度知らせない（埋まってまた空いたら知らせる）。
# 環境変数：LINE_BOT_TOKEN（メインBOTのチャネルアクセストークン）、LINE_TO（知らせる相手のLINEユーザーID）
#           DRY_RUN=1 ならLINEに送らず、知らせる内容を表示するだけ。
import datetime as dt, json, os, re, sys, io, urllib.request
import jpholiday
from playwright.sync_api import sync_playwright

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
JST = dt.timezone(dt.timedelta(hours=9))
TOP = 'https://yoyaku.city.saga.lg.jp/web/'
FACILITIES = [('佐賀市立体育館', '競技場'), ('佐賀勤労者体育センター', '競技場'), ('佐賀市立諸富文化体育館', 'アリーナ')]
# 知らせる面の広さ（全面と1/2面だけ。1/4面・1/6面・1/8面は練習に狭いので知らせない）
def big_enough(men):
    return men.startswith('全面') or men.startswith('１／２面') or men.startswith('1/2面')
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'state.json')


def wanted(day, start, end):
    """その日・その枠を知らせるか（start/end は 'HH:MM'）"""
    off = day.weekday() >= 5 or jpholiday.is_holiday(day)
    lo, hi = ('09:00', '20:30') if off else ('16:00', '20:30')
    return start >= lo and end <= hi


def go(pg, sel):
    """押して、画面が切り替わる（または書き換わり終わる）まで待つ。
    ボタンによって、画面ごと送り直すものと、一部だけ書き換えるものがあるので両方に対応する。"""
    pg.evaluate("window.__oldpage = 1")
    pg.click(sel)
    try:
        pg.wait_for_function("!window.__oldpage", timeout=8000)   # 画面ごと切り替わった
    except Exception:
        pass                                                      # 一部だけ書き換わった
    pg.wait_for_load_state('networkidle')


def open_month(pg, facility):
    pg.goto(TOP, wait_until='domcontentloaded')
    go(pg, '#rbtnYoyaku')
    for _ in range(8):
        el = pg.query_selector(f'input[id$="_chkShisetsu"][value="{facility}"]')
        if el:
            go(pg, f'#{el.get_attribute("id")}'); break
        go(pg, '#btnNextPage')
    else:
        raise RuntimeError(f'施設が見つからない: {facility}')
    go(pg, '#ucPCFooter_btnForward')
    go(pg, '#rbtnMonth')
    go(pg, '#ucPCFooter_btnForward')


def free_slots(pg, facility, room):
    """1か月分の表から、対象の部屋で ○/△ の日を選び、時間帯別の画面で空き枠を集める"""
    found = []
    pages = 0
    while pages < 2:   # 今の1か月と、次の期間（受付は使う日の前の月の16日から）
        pages += 1
        rows = pg.query_selector_all('table[id$="_dgTable"] tr')
        target = None
        for tr in rows:
            tds = tr.query_selector_all('td')
            if tds and tds[0].inner_text().strip().startswith(room):
                target = tr; break
        if target:
            ids = []
            for a in target.query_selector_all('a[id*="_b20"]'):
                if a.inner_text().strip() in ('○', '△'):
                    ids.append(a.get_attribute('id'))
            if ids:
                for i in ids:
                    go(pg, '#' + i)
                go(pg, '#ucPCFooter_btnForward')
                found += read_timeslots(pg, facility, room)
                go(pg, '#ucPCFooter_btnBack')
        nxt = pg.query_selector('a[id$="_lnkNextSpan"]')
        if not nxt:
            break
        go(pg, f'#{nxt.get_attribute("id")}')
    return found


def read_timeslots(pg, facility, room):
    out = []
    for tbl in pg.query_selector_all('table'):
        if tbl.query_selector('table'):      # 表の中に表がある外側の枠は読まない
            continue
        trs = tbl.query_selector_all('tr')
        if not trs:
            continue
        head = [c.inner_text().strip().replace('\n', '') for c in trs[0].query_selector_all('td,th')]
        if not head or '年' not in head[0] or '月' not in head[0]:
            continue
        m = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日', head[0])
        day = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        times = []
        for h in head[2:]:
            t = re.findall(r'(\d{1,2}:\d{2})', h)
            times.append((t[0].zfill(5), t[1].zfill(5)) if len(t) == 2 else None)
        for tr in trs[1:]:
            cells = [c.inner_text().strip() for c in tr.query_selector_all('td')]
            if len(cells) < 3:
                continue
            men = cells[0]
            for (sym, tm) in zip(cells[2:], times):
                if tm and sym in ('○', '△') and wanted(day, *tm) and big_enough(men):
                    out.append({'facility': facility, 'room': room, 'men': men, 'date': day.isoformat(),
                                'start': tm[0], 'end': tm[1], 'sym': sym})
    return out


def push_line(text):
    token, to = os.environ.get('LINE_BOT_TOKEN'), os.environ.get('LINE_TO')
    if os.environ.get('DRY_RUN') == '1' or not token or not to:
        print('---- LINE（送信なし）----\n' + text)
        return
    body = json.dumps({'to': to, 'messages': [{'type': 'text', 'text': text[:4900]}]}).encode()
    req = urllib.request.Request('https://api.line.me/v2/bot/message/push', data=body,
                                 headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
    urllib.request.urlopen(req, timeout=30).read()


def main():
    WD = '月火水木金土日'
    allfree = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        for fac, room in FACILITIES:
            pg = b.new_page(viewport={'width': 1280, 'height': 900}, locale='ja-JP')
            try:
                open_month(pg, fac)
                allfree += free_slots(pg, fac, room)
            except Exception as e:
                print(f'⚠ {fac}: {e}')
            pg.close()
        b.close()

    old = json.load(open(STATE, encoding='utf-8')) if os.path.exists(STATE) else {}
    keyof = lambda s: f"{s['facility']}|{s['men']}|{s['date']}|{s['start']}"
    now = {keyof(s): s for s in allfree}
    new = [s for k, s in now.items() if k not in old]
    json.dump(now, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'空き {len(now)} 枠（新しい空き {len(new)} 枠）')

    if new:
        new.sort(key=lambda s: (s['date'], s['facility'], s['start']))
        lines = ['🏀 体育館に空きが出ました']
        cur = None
        for s in new:
            d = dt.date.fromisoformat(s['date'])
            h = f"{d.month}/{d.day}（{WD[d.weekday()]}{'・祝' if jpholiday.is_holiday(d) else ''}）{s['facility']} {s['room']}"
            if h != cur:
                lines.append(''); lines.append('■ ' + h); cur = h
            lines.append(f"・{s['start']}〜{s['end']} {s['men']}{'（一部）' if s['sym'] == '△' else ''}")
        lines += ['', '予約はこちら：', 'https://yoyaku.city.saga.lg.jp/web/']
        push_line('\n'.join(lines))


if __name__ == '__main__':
    main()
