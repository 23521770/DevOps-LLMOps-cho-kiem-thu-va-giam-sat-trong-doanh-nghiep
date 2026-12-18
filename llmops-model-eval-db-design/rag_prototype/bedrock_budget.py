"""Chặn API Bedrock khi không còn ngân sách ước tính; ledger SQLite bền vững."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import sqlite3

APPLICATION_ID = 0x4E543548
SCHEMA_VERSION = 1
MAX_BUDGET_MICROUSD = 5_000_000
MAX_CALLS = 100


class BudgetError(RuntimeError):
    pass


def _path(value):
    path = Path(value)
    if not path.is_absolute() or not path.parent.is_dir() or path.is_symlink():
        raise BudgetError('Ledger phải là file thường trên đường dẫn tuyệt đối đã chuẩn bị.')
    return path


def _connect(path):
    path = _path(path)
    if not path.is_file():
        raise BudgetError('Ledger chưa tồn tại; không tự tạo hoặc reset ngân sách.')
    try:
        return sqlite3.connect(path.as_uri() + '?mode=rw',
                               uri=True, timeout=5, isolation_level=None)
    except sqlite3.Error as exc:
        raise BudgetError('Không mở được ledger; chặn Bedrock.') from exc


def _policy(connection):
    if (connection.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID
            or connection.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION):
        raise BudgetError('Ledger sai định dạng; không tự tạo lại.')
    policies = connection.execute('SELECT budget_microusd, max_calls FROM policy').fetchall()
    if len(policies) != 1:
        raise BudgetError('Ledger thiếu policy duy nhất.')
    budget, calls = policies[0]
    if type(budget) is not int or type(calls) is not int or not 0 < budget <= MAX_BUDGET_MICROUSD or not 0 < calls <= MAX_CALLS:
        raise BudgetError('Policy ledger không hợp lệ.')
    return budget, calls


def _usage(connection, budget, max_calls):
    count, total, invalid = connection.execute(
        "SELECT COUNT(*), COALESCE(SUM(amount_microusd), 0), "
        "COALESCE(SUM(CASE WHEN typeof(amount_microusd) != 'integer' OR amount_microusd <= 0 THEN 1 ELSE 0 END),0) FROM reservations"
    ).fetchone()
    if invalid or type(total) is not int or not 0 <= count <= max_calls or not 0 <= total <= budget:
        raise BudgetError('Ledger có dữ liệu không hợp lệ; chặn Bedrock.')
    return count, total


def initialize(path, budget_microusd, max_calls):
    """Tạo ledger một lần; không ghi đè file đã có hoặc xóa khi tạo lỗi."""
    path = _path(path)
    if (type(budget_microusd) is not int or not 0 < budget_microusd <= MAX_BUDGET_MICROUSD
            or type(max_calls) is not int or not 0 < max_calls <= MAX_CALLS):
        raise BudgetError('Ngân sách phải >0 và <=5 USD; số lượt từ 1 đến 100.')
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        os.close(fd)
        with closing(_connect(path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute(f'PRAGMA application_id={APPLICATION_ID}')
            db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
            db.execute('CREATE TABLE policy (budget_microusd INTEGER NOT NULL, max_calls INTEGER NOT NULL)')
            db.execute('CREATE TABLE reservations (id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, amount_microusd INTEGER NOT NULL CHECK(amount_microusd > 0))')
            db.execute('INSERT INTO policy VALUES (?, ?)', (budget_microusd, max_calls))
            db.commit()
    except (OSError, sqlite3.Error) as exc:
        raise BudgetError('Không tạo được ledger; giữ hiện trạng để đối soát, không tự reset.') from exc


class BedrockBudget:
    def __init__(self, path):
        self.path = _path(path)
        self.check()

    @classmethod
    def from_environment(cls):
        path = os.getenv('RAG_BEDROCK_LEDGER_PATH', '')
        if not path:
            raise BudgetError('Chưa cấu hình RAG_BEDROCK_LEDGER_PATH; API Bedrock bị chặn.')
        return cls(path)

    def check(self):
        try:
            with closing(_connect(self.path)) as db, db:
                return _policy(db)
        except sqlite3.Error as exc:
            raise BudgetError('Ledger lỗi; chặn Bedrock.') from exc

    def status(self):
        try:
            with closing(_connect(self.path)) as db, db:
                db.execute('BEGIN')
                budget, max_calls = _policy(db)
                count, total = _usage(db, budget, max_calls)
                return {'status': 'BUDGET_LEDGER_STATUS', 'budget_microusd': budget,
                        'reserved_microusd': total, 'max_calls': max_calls, 'calls_reserved': count}
        except sqlite3.Error as exc:
            raise BudgetError('Không đọc được ledger.') from exc

    def reserve(self, system_prompt, user_prompt, max_output_tokens):
        # 2/10 USD per million token cao hơn giá tham khảo Haiku US/AU Geo; không là hóa đơn/hard cap AWS.
        input_bound = len((system_prompt + user_prompt).encode('utf-8')) + 8192
        if input_bound > 100_000 or type(max_output_tokens) is not int or not 1 <= max_output_tokens <= 1024:
            raise BudgetError('Prompt hoặc output vượt phạm vi dự toán; chặn Bedrock.')
        amount = 2 * input_bound + 10 * max_output_tokens  # micro-USD
        try:
            with closing(_connect(self.path)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                budget, max_calls = _policy(db)
                count, total = _usage(db, budget, max_calls)
                if count >= max_calls or total + amount > budget:
                    raise BudgetError('Hết lượt hoặc ngân sách dự toán; không gọi Bedrock.')
                db.execute('INSERT INTO reservations(created_at, amount_microusd) VALUES (?, ?)',
                           (datetime.now(timezone.utc).isoformat(), amount))
                db.commit()
        except sqlite3.Error as exc:
            raise BudgetError('Không ghi được reservation; chặn Bedrock.') from exc
        return amount


def attach_guard(generator, guard):
    """Ghi reservation trước SDK call; giữ reservation kể cả timeout/lỗi."""
    from .generator import ProviderError, SYSTEM_PROMPT
    original = generator._generate_bedrock

    def guarded(user_prompt):
        try:
            guard.reserve(SYSTEM_PROMPT, user_prompt, generator.max_tokens)
        except BudgetError as exc:
            raise ProviderError('BUDGET_BLOCKED', str(exc)) from exc
        return original(user_prompt)

    generator._generate_bedrock = guarded


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--initialize', action='store_true')
    action.add_argument('--status', action='store_true')
    parser.add_argument('--path', required=True)
    parser.add_argument('--budget-usd')
    parser.add_argument('--max-calls', type=int)
    args = parser.parse_args()
    try:
        if args.status:
            if args.budget_usd is not None or args.max_calls is not None:
                raise BudgetError('Status không nhận budget hay số lượt.')
            print(json.dumps(BedrockBudget(args.path).status(), sort_keys=True))
            return
        if args.budget_usd is None or args.max_calls is None:
            raise BudgetError('Khởi tạo cần budget và số lượt.')
        budget = Decimal(args.budget_usd) * 1_000_000
        if not budget.is_finite() or budget != budget.to_integral_value() or not 0 < budget <= MAX_BUDGET_MICROUSD:
            raise BudgetError('Budget phải là số USD >0, <=5 và tối đa 6 chữ số thập phân.')
        initialize(args.path, int(budget), args.max_calls)
        print('BUDGET_LEDGER_INITIALIZED')
    except (BudgetError, InvalidOperation, ValueError):
        parser.exit(2, 'Không khởi tạo ledger; đối soát trước khi chạy lại.\n')


if __name__ == '__main__':
    main()
