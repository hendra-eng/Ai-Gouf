"""Read-only GL Detail metadata. All amounts and accounts come from existing GL rows."""
from collections import defaultdict
from datetime import date, datetime

from sqlalchemy import or_, func
import db_client as dbc


def _chunks(values, size=1000):
    values = sorted(set(values))
    for i in range(0, len(values), size):
        yield values[i:i+size]


def _get(obj, *names):
    for name in names:
        value = getattr(obj, name, None)
        if value is not None and value != "":
            return value
    return None


def _iso(value):
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def _cents(value):
    return int(round(round(float(value or 0), 2) * 100))


def _source(journal_id):
    prefix, _, identity = journal_id.partition(":")
    return prefix.removesuffix("_rv"), identity, prefix.endswith("_rv")


def _bank_ref(value):
    """Referensi dari rekening koran. Kolom CBG/TELLER/KODE/KATEGORI ikut terbaca
    sebagai referensi, jadi hanya teks >= 6 karakter yang mengandung angka."""
    value = str(value or "").strip()
    return value if len(value) >= 6 and any(c.isdigit() for c in value) else None


def _reference(kind, obj, row):
    """Reference No. dari data asli sistem; None bila memang tidak ada."""
    extra = row.get("tambahan") or {}
    if kind == "sales":
        return _get(obj, "invoice_no")
    if kind == "purchase":
        own = _get(obj, "purchase_no")
        # Import Center mengisi source_ref dengan purchase_no sendiri: lewati.
        source_ref = _get(obj, "source_ref")
        return (source_ref if source_ref != own else None) or _get(obj, "invoice_number", "po_number")
    if kind == "cash_bank":
        own = _get(obj, "tx_number")
        ref = _get(obj, "reference")
        if _get(obj, "source") == "bank_feed":  # disalin dari mutasi bank
            ref = _bank_ref(ref)
        if ref == own:
            ref = None
        return ref or _bank_ref(extra.get("payment_id")) or extra.get("order_id") or None
    if kind == "je" and str(_get(obj, "source_type") or "") in ("Import", "Settlement"):
        return None  # source_reference berisi ID internal (batch / event)
    return _get(obj, "source_reference", "source_ref", "reference_no", "reference")


def attach_detail(session, rows, company_id, start, end, coa):
    period = [r for r in rows if r.get("tanggal") and start <= r["tanggal"] <= end]
    groups = defaultdict(list)
    ids = defaultdict(set)
    for row in period:
        jid = row["jurnal_id"]
        groups[jid].append(row)
        kind, identity, _ = _source(jid)
        ids[kind].add(identity)

    models = {
        "je": (dbc.JournalEntryDraft, "management_client_id"),
        "sales": (dbc.SalesInvoice, "management_client_id"),
        "purchase": (dbc.PurchaseTransaction, "management_client_id"),
        "cash_bank": (dbc.BankCashTransaction, "client_id"),
        "other": (dbc.OtherTransaction, "client_id"),
        "fixed_asset": (dbc.FixedAssetJournal, "client_id"),
        "inventory": (dbc.InventoryJournal, "client_id"),
    }
    sources = {}
    for kind, identities in ids.items():
        if kind not in models:
            continue
        model, company_field = models[kind]
        for chunk in _chunks(identities):
            for obj in session.query(model).filter(getattr(model, company_field) == company_id, model.id.in_(chunk)).all():
                sources[kind, str(obj.id)] = obj

    # Registry is the authoritative voucher and posting sequence, including reversals.
    registry = {}
    for chunk in _chunks(identity for kind_ids in ids.values() for identity in kind_ids):
        for obj in session.query(dbc.JournalVoucher).filter(
            dbc.JournalVoucher.company_id == company_id,
            or_(dbc.JournalVoucher.source_id.in_(chunk), dbc.JournalVoucher.original_source_id.in_(chunk)),
        ).all():
            registry[obj.source_kind, str(obj.source_id), obj.event] = obj
    for chunk in _chunks(str(v.original_source_id) for v in registry.values() if v.original_source_id):
        for obj in session.query(dbc.JournalVoucher).filter(
            dbc.JournalVoucher.company_id == company_id, dbc.JournalVoucher.source_id.in_(chunk),
        ).all():
            registry[obj.source_kind, str(obj.source_id), obj.event] = obj
    children = defaultdict(set)
    for voucher in registry.values():
        if voucher.original_source_id and voucher.voucher_no:
            children[voucher.original_source_kind, str(voucher.original_source_id)].add(voucher.voucher_no)

    customers = {}
    sales_fx = {}
    for chunk in _chunks(ids.get("sales", [])):
        for invoice_id, code in session.query(dbc.SalesInvoiceDetail.invoice_id, dbc.ArCustomer.code).join(
            dbc.ArCustomer, dbc.ArCustomer.id == dbc.SalesInvoiceDetail.customer_id,
        ).filter(dbc.SalesInvoiceDetail.invoice_id.in_(chunk), dbc.ArCustomer.client_id == company_id).all():
            customers[str(invoice_id)] = code

    for chunk in _chunks(i for (kind, i), obj in sources.items() if kind == "sales" and _get(obj, "foreign_amount") is not None):
        sl = dbc.SalesInvoiceLine
        for iid, dpp, tax in session.query(sl.invoice_id, func.sum(sl.dpp), func.sum(sl.tax_amount)).filter(
            sl.invoice_id.in_(chunk),
        ).group_by(sl.invoice_id).all():
            sales_fx[str(iid)] = (dpp, tax)

    je_approvals = {}
    log = dbc.JournalEntryActivityLog
    for chunk in _chunks(ids.get("je", [])):
        for approval in session.query(log).filter(
            log.draft_id.in_(chunk), log.event_type == "Approved", log.deleted_at.is_(None),
        ).order_by(log.created_at, log.id).all():
            je_approvals[str(approval.draft_id)] = approval

    actor_ids = set()
    for obj in sources.values():
        for attr in ("created_by", "approved_by", "approved_by_id", "posted_by", "reversed_by", "edited_by"):
            value = _get(obj, attr)
            if value:
                actor_ids.add(str(value))
    # Only retrieve display names for actors attached to these authorized transactions.
    users = {}
    for chunk in _chunks(actor_ids):
        import uuid
        valid = []
        for value in chunk:
            try:
                valid.append(str(uuid.UUID(value)))
            except ValueError:
                pass
        if valid:
            users.update({str(uid): name for uid, name in session.query(dbc.User.id_user, dbc.User.nama_user).filter(dbc.User.id_user.in_(valid)).all()})

    def actor(obj, role):
        named = _get(obj, role + "_by_name")
        uid = _get(obj, role + "_by_id", role + "_by")
        return named or (users.get(str(uid)) or str(uid) if uid else None)

    company = session.query(dbc.Client.client_code, dbc.Client.nama).filter(dbc.Client.id == company_id).first()
    company_info = {"company_code": company[0], "company_name": company[1]} if company else {}
    accounts = {str(c["acc_no"]).strip(): c for c in coa if c.get("acc_no")}

    def account_code(code):
        return accounts.get(str(code), {}).get("source_acc_no") or code

    for jid, lines in groups.items():
        kind, identity, reverse = _source(jid)
        obj = sources.get((kind, identity))
        registry_kind = "journal_entry" if kind == "je" else kind
        voucher = registry.get((registry_kind, identity, "reversal" if reverse else "original"))
        first = lines[0]
        voucher_no = _get(voucher, "voucher_no") or first.get("journal_voucher_no")
        if kind in ("fixed_asset", "inventory"):
            voucher_no = first.get("nomor")  # native journal number (outside voucher register)
        status = "posted" if reverse else str(first.get("status") or "").lower()
        posted = status in ("posted", "paid", "partial", "reversed")
        reversal_of = _get(obj, "reversal_of")
        is_reversal = reverse or bool(reversal_of) or first.get("voucher_type") == "RJV"
        original_no = None
        if reverse:
            original_no = _get(obj, "journal_voucher_no") or (_get(obj, "journal_no") if kind in ("fixed_asset", "inventory") else None)
        elif voucher and voucher.original_source_id:
            original = registry.get((voucher.original_source_kind, str(voucher.original_source_id), "original"))
            original_no = _get(original, "voucher_no")
        reversal_nos = sorted(children.get((registry_kind, identity), set()) | ({str(_get(obj, "reversal_voucher_no"))} if _get(obj, "reversal_voucher_no") else set()))
        source_type = str(_get(obj, "source_type") or "")
        journal_type = ("Reversal" if is_reversal else "Closing" if first.get("sumber") == "year_end_closing" else
                        "Opening Balance" if "opening" in source_type.lower() else "Adjustment" if first.get("is_adjustment") else
                        _get(obj, "journal_type") or "Standard")
        reference = _reference(kind, obj, first)
        document = _get(obj, "invoice_no", "invoice_number")
        if kind == "cash_bank":
            document = (first.get("tambahan") or {}).get("order_id") or None
        document_date = _get(obj, "invoice_date", "reference_date")
        partner_name = _get(obj, "customer_name", "vendor_name", "counterparty")
        partner_type = "Customer" if kind == "sales" else "Vendor" if kind == "purchase" else None
        if kind == "cash_bank":
            source = str(_get(obj, "source") or "").lower()
            partner_type = {"ar": "Customer", "ap": "Vendor"}.get(source)
        if kind == "other" and "intercompany" in str(_get(obj, "type_key") or "").lower():
            intercompany = partner_name
        else:
            intercompany = None
        currency = str(_get(obj, "currency") or "").upper() or None
        rate = _get(obj, "exchange_rate", "fx_rate")
        if currency == "IDR":
            rate = 1
        currency = str(currency) if currency else None
        diff = sum(_cents(r.get("debit")) - _cents(r.get("kredit")) for r in lines)
        approval_log = je_approvals.get(identity) if kind == "je" and status in ("approved", "posted") else None
        common = {
            **company_info,
            "journal_no": voucher_no,
            "journal_type": journal_type, "journal_status": ("Posted" if status in ("paid", "partial") else status.title()) or None,
            "posting_sequence": _get(voucher, "posting_sequence") or first.get("voucher_posting_sequence"),
            "posting_date": _iso((first["tanggal"] if reverse else _get(obj, "posting_date") or first["tanggal"]) if posted else None),
            "fiscal_year": first["tanggal"].year, "accounting_period": first["tanggal"].strftime("%Y-%m"),
            "reference_no": reference, "document_no": document, "document_date": _iso(document_date),
            "header_description": _get(obj, "description"),
            "partner_type": partner_type, "partner_code": customers.get(identity) if kind == "sales" else _get(obj, "vendor_code", "counterparty_code"),
            "partner_name": partner_name, "due_date": _iso(_get(obj, "due_date")),
            "currency_code": currency, "exchange_rate": float(rate) if rate is not None else None,
            "intercompany_partner": intercompany, "reversal_flag": "Yes" if is_reversal else "No",
            "original_journal_no": original_no, "reversal_journal_no": ", ".join(reversal_nos) if not is_reversal else voucher_no,
            "created_by": actor(obj, "created"), "created_at": _iso(_get(obj, "created_at")),
            "approved_by": actor(obj, "approved") or _get(approval_log, "performed_by"),
            "approved_at": _iso(_get(obj, "approved_at") or _get(approval_log, "created_at")),
            "posted_by": actor(obj, "reversed" if reverse else "posted"),
            "posted_at": _iso(_get(obj, "reversed_at" if reverse else "posted_at")),
            "last_modified_by": actor(obj, "edited"), "last_modified_at": _iso(_get(obj, "edited_at")),
            "journal_difference_idr": diff / 100, "journal_validation": "Balanced" if diff == 0 else "Unbalanced",
        }
        debit_accounts = {str(r.get("account_code")): r.get("account_name") for r in lines if _cents(r.get("debit")) != 0}
        credit_accounts = {str(r.get("account_code")): r.get("account_name") for r in lines if _cents(r.get("kredit")) != 0}
        for line_no, row in enumerate(lines, 1):
            code = str(row.get("account_code") or "")
            account = accounts.get(code, {})
            opposite = credit_accounts if _cents(row.get("debit")) and not _cents(row.get("kredit")) else debit_accounts if _cents(row.get("kredit")) and not _cents(row.get("debit")) else {}
            counter_code, counter_name = next(iter(opposite.items())) if len(opposite) == 1 else ("MULTIPLE", "Multiple accounts") if opposite else (None, None)
            segment = row.get("segmen") or {}
            original_debit = round(float(row.get("debit") or 0), 2) if currency == "IDR" else None
            original_credit = round(float(row.get("kredit") or 0), 2) if currency == "IDR" else None
            # Use recorded foreign values, never divide legacy IDR amounts by an assumed rate.
            if currency and currency != "IDR":
                line_id = str(row.get("detail_line_id") or "")
                foreign = None
                if kind == "sales" and _get(obj, "foreign_amount") is not None:
                    if line_id.endswith(":piutang"):
                        foreign = _get(obj, "foreign_amount")
                    elif identity in sales_fx and line_id.endswith(":pendapatan"):
                        foreign = sales_fx[identity][0]
                    elif identity in sales_fx and line_id.endswith(":ppn"):
                        foreign = sales_fx[identity][1]
                elif kind == "purchase" and line_id.endswith(":ap") and _get(obj, "foreign_amount") is not None and _get(obj, "total") == _get(obj, "accounts_payable"):
                    foreign = _get(obj, "foreign_amount")
                elif kind == "cash_bank" and line_id.endswith(":bank"):
                    foreign = _get(obj, "fx_amount")
                if foreign is not None:
                    if _cents(row.get("debit")) and not _cents(row.get("kredit")):
                        original_debit, original_credit = float(foreign), 0
                    elif _cents(row.get("kredit")) and not _cents(row.get("debit")):
                        original_debit, original_credit = 0, float(foreign)
            row["detail"] = {
                **common,
                "journal_line_no": row.get("detail_line_no") or line_no,
                "journal_line_id": row.get("detail_line_id"),
                "account_code": account_code(code),
                "account_head": account.get("account_head"), "account_sub": account.get("account_sub"),
                "ifrs_aligned_group": account.get("international_standard_group"),
                "standard_account_code": account.get("standard_account_code"), "ifrs_taxonomy_reference": account.get("ifrs_taxonomy_reference"),
                "counter_account_code": account_code(counter_code), "counter_account_name": counter_name,
                "original_debit": original_debit,
                "original_credit": original_credit,
                "branch_name": segment.get("branch"), "department": segment.get("department"),
                "cost_center": segment.get("cost_center"), "project_name": segment.get("project"),
            }
    return company_info
