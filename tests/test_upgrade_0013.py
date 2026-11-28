"""Upgrading a database that already has a ledger: it is backed up first, nothing is lost (views over
the ledger included, as the preview has), and the statement rows behind the ledger can be deleted
afterwards (undoing an import)."""

import sqlite3

from alembic import command

from pfos import config
from pfos.db import migrate


def test_upgrade_keeps_data_backs_up_and_unblocks_deletes(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "finance.db")
    command.upgrade(migrate.alembic_config(), "0012")
    con = sqlite3.connect(config.DB_PATH)
    con.executescript(
        """
        INSERT INTO accounts (id, name, kind, institution, source_parser, last4, opening_balance_paise, opening_date,
                              asset_class, currency, is_archived, sort_order)
               VALUES (1, 'Test savings', 'bank', '', '', '', 0, '2026-01-01', '', 'INR', 0, 0);
        INSERT INTO transactions (id, account_id, date, amount_paise, direction, txn_type, description, raw_narration,
                                  payment_method, reference, tag_source, review_status, is_emi_conversion, note,
                                  counterparty_name, counterparty_kind, ai_suggestion)
               VALUES (7, 1, '2026-02-01', 500, 'out', 'expense', '', 'TEA', 'upi', '', 'rule', 'reviewed', 0, '',
                       '', '', '');
        INSERT INTO ledger_accounts (id, code, name, type, legacy_account_id) VALUES (1, 'Assets:Bank:Test', 'Test', 'asset', 1);
        INSERT INTO statement_lines (id, ledger_account_id, date, amount_paise, direction, raw_text, fingerprint,
                                     legacy_transaction_id)
               VALUES (1, 1, '2026-02-01', 500, 'out', 'TEA', 'fp1', 7);
        CREATE VIEW v_lines AS SELECT l.id, a.code FROM statement_lines l JOIN ledger_accounts a ON a.id = l.ledger_account_id;
        CREATE TABLE _alembic_tmp_statement_lines (id INTEGER);
        """
    )
    con.commit()
    con.close()

    migrate.upgrade_to_latest()

    assert list((tmp_path / "backups").glob("finance-*-before-upgrade-0012-to-0013.db"))
    con = sqlite3.connect(config.DB_PATH)
    con.execute("PRAGMA foreign_keys=ON")
    assert con.execute("SELECT legacy_transaction_id FROM statement_lines").fetchone() == (7,)
    con.execute("DELETE FROM transactions WHERE id = 7")  # refused before 0013
    assert con.execute("SELECT legacy_transaction_id FROM statement_lines").fetchone() == (None,)
    assert con.execute("SELECT count(*) FROM waiting_answers").fetchone() == (0,)
    assert con.execute("SELECT code FROM v_lines").fetchall() == [("Assets:Bank:Test",)]  # the view is back
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name LIKE '_alembic_tmp_%'").fetchall()
    con.close()
