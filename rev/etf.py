"""ETF配息: port of LoadEtfFunds / ReadDistributions / PayoutGroup / WriteEtfRow."""
from datetime import date, timedelta

from . import net
from .net import log, to_number, val

DAYS_ETF_PRICE, DAYS_ETF_DIVIDEND = 15, 400
MONTHS, QUARTERS = 12, 4
MONTHLY_GAP, QUARTERLY_GAP = 45, 120
GROUP_MONTHLY, GROUP_QUARTERLY, GROUP_SPARSE, GROUP_NONE = 1, 2, 3, 4
GROUPS = [(GROUP_MONTHLY, '月配息（近12個月）', MONTHS),
          (GROUP_QUARTERLY, '季配息（近4季）', QUARTERS),
          (GROUP_SPARSE, '半年配或年配（近4季）', QUARTERS),
          (GROUP_NONE, '查無配息紀錄', 0)]


def read_distributions(code, today):
    payouts = {}
    start = today - timedelta(days=DAYS_ETF_DIVIDEND)
    records = net.finmind('TaiwanStockDividendResult', code, start)
    for rec in records or []:
        paid = to_number(rec.get('stock_and_cache_dividend'))
        if rec.get('stock_or_cache_dividend') == '息' and paid is not None:
            payouts[str(rec.get('date'))] = paid
    if not payouts:
        records = net.finmind('TaiwanStockDividend', code, start)
        for rec in records or []:
            ex = str(rec.get('CashExDividendTradingDate') or '')
            if ex and ex <= today.isoformat():
                payouts[ex] = val(rec.get('CashEarningsDistribution')) + val(rec.get('CashStatutorySurplus'))
    return payouts


def payout_group(payouts):
    if len(payouts) <= 1:
        return GROUP_SPARSE
    days = sorted(payouts)
    gap = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days / (len(payouts) - 1)
    if gap <= MONTHLY_GAP:
        return GROUP_MONTHLY
    if gap <= QUARTERLY_GAP:
        return GROUP_QUARTERLY
    return GROUP_SPARSE


def period_index(iso, periods):
    y, m = int(iso[:4]), int(iso[5:7])
    return y * 12 + m - 1 if periods == MONTHS else y * 4 + (m - 1) // 3


def period_label(index, periods):
    return f'{index // 12}-{index % 12 + 1:02d}' if periods == MONTHS else f'{index // 4}Q{index % 4 + 1}'


def load_funds(cfg, today, name_lookup):
    funds = []
    for item in cfg['ETF清單']:
        code = str(item['code']).strip().upper()
        if not code:
            continue
        if not net.is_valid_code(code):
            log('WARN', f'略過格式不符的 ETF 代號：{code}')
            continue
        fund = {'code': code, 'name': item.get('name') or name_lookup(code), 'note': item.get('note') or '',
                'group': GROUP_NONE, 'payouts': {}, 'price': None}
        records = net.finmind('TaiwanStockPrice', code, today - timedelta(days=DAYS_ETF_PRICE))
        for rec in records or []:
            p = to_number(rec.get('close'))
            if p is not None and p > 0:
                fund['price'] = p
        if fund['price'] is None:
            net.Stats.failures += 1
            log('WARN', f'{code} 的ETF 股價下載失敗，相關欄位留空')
        else:
            fund['payouts'] = read_distributions(code, today)
            if not fund['payouts']:
                log('WARN', f'{code} 查無配息紀錄，配息欄留空')
            else:
                fund['group'] = payout_group(fund['payouts'])
        funds.append(fund)
    return funds


def table(funds, today):
    """[(title, headers, rows)] one block per group, rows ready to print."""
    blocks = []
    cutoff = (today - timedelta(days=365)).isoformat()
    for group, title, periods in GROUPS:
        members = [f for f in funds if f['group'] == group]
        if not members:
            continue
        latest = period_index(today.isoformat(), periods)
        labels = [period_label(latest - periods + i, periods) for i in range(1, periods + 1)]
        rows = []
        for f in members:
            cells = [None] * periods
            year_total = None
            if f['payouts']:
                year_total = 0.0
                for ex, amt in f['payouts'].items():
                    if ex > cutoff:
                        year_total += amt
                    col = periods - 1 - (latest - period_index(ex, periods))
                    if 0 <= col < periods:
                        cells[col] = (cells[col] or 0) + amt
            yld = year_total / f['price'] if year_total is not None and f['price'] else None
            rows.append({'code': f['code'], 'name': f['name'], 'note': f['note'], 'price': f['price'],
                         'year_total': year_total, 'yield': yld, 'periods': cells})
        blocks.append((title, labels, rows))
    return blocks
