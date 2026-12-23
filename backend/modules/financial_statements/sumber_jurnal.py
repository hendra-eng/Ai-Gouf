"""Official Financial Statements always read finalized postings (incl. valid reversals).
Working/unposted journals remain available in the explicit GL/TB Working scope.
The old FS_TERMASUK_BELUM_POSTED environment override is intentionally retired:
an official report must never silently switch to draft-inclusive data.
"""
def termasuk_belum_posted() -> bool:
    return False
