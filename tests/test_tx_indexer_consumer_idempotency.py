from app.services.tx_indexer import FetchedPage, IndexedTransaction, TxIndexer


HASH = "a" * 64


def _record(paging_token: str = "100") -> dict:
    return {
        "transaction_hash": HASH,
        "type": "payment",
        "amount": "10.0000000",
        "asset_code": "USDC",
        "from": "GAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAWHF",
        "to": "GBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBXY",
        "created_at": "2026-10-20T12:00:00Z",
        "paging_token": paging_token,
    }


class ModernSource:
    def __init__(self, records):
        self.records = records

    def fetch_payments(self, cursor, limit):
        return FetchedPage(records=self.records, next_cursor="100")


class RecordingSink:
    def __init__(self):
        self.transactions: list[IndexedTransaction] = []

    def upsert_many(self, transactions):
        batch = list(transactions)
        self.transactions.extend(batch)
        return len(batch)


def test_modern_consumer_deduplicates_repeated_horizon_hashes_in_a_page():
    sink = RecordingSink()
    indexer = TxIndexer(ModernSource([_record(), _record("101")]), sink, batch_size=10)

    result = indexer.run_once()

    assert result.fetched == 2
    assert result.inserted == 1
    assert [transaction.transaction_hash for transaction in sink.transactions] == [HASH]
