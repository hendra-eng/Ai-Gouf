"""
modules/planning/budget_v1.py
==============================
Anggaran tahunan dan skenario untuk halaman Budget & Forecast (tabel migration 88).

    GET    /api/v1/planning/getForecastAssumption    anggaran tersimpan, atau null kalau belum pernah dibuat
    POST   /api/v1/planning/saveForecastAssumption   simpan anggaran (Supervisor+)
    GET    /api/v1/planning/getScenarios             skenario tersimpan
    POST   /api/v1/planning/addScenario              tambah skenario (Supervisor+)
    DELETE /api/v1/planning/deleteScenario           hapus skenario (Supervisor+)

Nilai uang dalam rupiah penuh. Tidak ada anggaran bawaan: perusahaan tanpa anggaran ditampilkan sebagai "belum ada".
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text

import db_client as dbc
from ..auth.v1 import get_current_user_v1
from ..management.clients_v1 import _require_level_v1
from ..transactions import bank_cash_helpers as bc
from ..transactions.je_controls import company_access

router = APIRouter(prefix="/api/v1/planning", tags=["planning-budget-v1"])
_SUPERVISOR = _require_level_v1(bc.LEVEL_INPUT)
_KOLOM = ("base_revenue", "base_opex", "revenue_growth_pct", "cogs_pct", "opex_growth_pct", "collection_rate_pct", "tax_rate_pct", "capex", "interest_expense")
_SKENARIO = ("revenue_growth_pct", "cogs_pct", "opex_growth_pct", "tax_rate_pct")
_UANG = dict(ge=0, le=1e17, allow_inf_nan=False)


class BudgetIn(BaseModel):
    tahun: Optional[int] = Field(None, ge=1900, le=9998)
    base_revenue: float = Field(..., **_UANG)
    base_opex: float = Field(..., **_UANG)
    revenue_growth_pct: float = Field(0, ge=-100, le=1000, allow_inf_nan=False)
    cogs_pct: float = Field(0, ge=0, le=100, allow_inf_nan=False)
    opex_growth_pct: float = Field(0, ge=-100, le=1000, allow_inf_nan=False)
    collection_rate_pct: float = Field(100, ge=0, le=100, allow_inf_nan=False)
    tax_rate_pct: float = Field(0, ge=0, le=100, allow_inf_nan=False)
    capex: float = Field(0, **_UANG)
    interest_expense: float = Field(0, **_UANG)


class ScenarioIn(BaseModel):
    tahun: Optional[int] = Field(None, ge=1900, le=9998)
    nama_skenario: str = Field(..., min_length=1, max_length=120)
    revenue_growth_pct: Optional[float] = Field(None, ge=-100, le=1000, allow_inf_nan=False)
    cogs_pct: Optional[float] = Field(None, ge=0, le=100, allow_inf_nan=False)
    opex_growth_pct: Optional[float] = Field(None, ge=-100, le=1000, allow_inf_nan=False)
    tax_rate_pct: Optional[float] = Field(None, ge=0, le=100, allow_inf_nan=False)


def _angka(v: Any) -> Any:
    return None if v is None else float(v)


def _tahun(t: Optional[int]) -> int:
    return t or date.today().year


@router.get("/getForecastAssumption", summary="Anggaran tersimpan untuk satu tahun")
def ambil(client_id: UUID = Query(...), tahun: Optional[int] = Query(None, ge=1900, le=9998), u: Dict[str, Any] = Depends(get_current_user_v1)):
    company_access(u, str(client_id))
    with dbc.SessionLocal() as s:
        r = s.execute(text("select * from planning_budgets where client_id=:c and fiscal_year=:t"), {"c": str(client_id), "t": _tahun(tahun)}).mappings().first()
    return {"assumption": None if r is None else {
        "tahun": r["fiscal_year"], **{k: _angka(r[k]) for k in _KOLOM}, "updated_at": r["updated_at"].isoformat(), "updated_by": r["updated_by_name"]}}


@router.post("/saveForecastAssumption", summary="Simpan anggaran (Supervisor+)")
def simpan(p: BudgetIn, client_id: UUID = Query(...), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    company_access(u, str(client_id))
    kolom = ", ".join(_KOLOM)
    with dbc.SessionLocal() as s:
        s.execute(text(f"""insert into planning_budgets (client_id, fiscal_year, {kolom}, updated_by, updated_by_name)
            values (:c, :t, {", ".join(":" + k for k in _KOLOM)}, :u, :n)
            on conflict (client_id, fiscal_year) do update set {", ".join(f"{k}=excluded.{k}" for k in _KOLOM)},
                updated_by=excluded.updated_by, updated_by_name=excluded.updated_by_name, updated_at=now()"""),
                  {"c": str(client_id), "t": _tahun(p.tahun), "u": u.get("id"), "n": bc._nama(u), **{k: getattr(p, k) for k in _KOLOM}})
        s.commit()
    return ambil(client_id, _tahun(p.tahun), u)


@router.get("/getScenarios", summary="Skenario tersimpan")
def daftar_skenario(client_id: UUID = Query(...), tahun: Optional[int] = Query(None, ge=1900, le=9998), u: Dict[str, Any] = Depends(get_current_user_v1)):
    company_access(u, str(client_id))
    with dbc.SessionLocal() as s:
        rows = s.execute(text("select * from planning_scenarios where client_id=:c and fiscal_year=:t order by created_at"),
                         {"c": str(client_id), "t": _tahun(tahun)}).mappings().all()
    return {"scenarios": [{"id": str(r["id"]), "nama_skenario": r["name"], **{k: _angka(r[k]) for k in _SKENARIO},
                           "is_base_case": False, "created_by": r["created_by_name"]} for r in rows]}


@router.post("/addScenario", summary="Tambah skenario (Supervisor+)")
def tambah_skenario(p: ScenarioIn, client_id: UUID = Query(...), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    company_access(u, str(client_id))
    if not p.nama_skenario.strip():
        raise HTTPException(422, "Enter a scenario name.")
    with dbc.SessionLocal() as s:
        if s.execute(text("select count(*) from planning_scenarios where client_id=:c and fiscal_year=:t"), {"c": str(client_id), "t": _tahun(p.tahun)}).scalar() >= 20:
            raise HTTPException(422, "20 scenarios are already saved for this year. Delete one first.")
        baru = s.execute(text("""insert into planning_scenarios (client_id, fiscal_year, name, revenue_growth_pct, cogs_pct, opex_growth_pct, tax_rate_pct, created_by, created_by_name)
            values (:c, :t, :nama, :revenue_growth_pct, :cogs_pct, :opex_growth_pct, :tax_rate_pct, :u, :n) returning id"""),
                         {"c": str(client_id), "t": _tahun(p.tahun), "nama": p.nama_skenario.strip(), "u": u.get("id"), "n": bc._nama(u), **{k: getattr(p, k) for k in _SKENARIO}}).scalar()
        s.commit()
    return {"id": str(baru)}


@router.delete("/deleteScenario", summary="Hapus skenario (Supervisor+)")
def hapus_skenario(scenario_id: UUID = Query(...), client_id: UUID = Query(...), u: Dict[str, Any] = Depends(_SUPERVISOR)):
    company_access(u, str(client_id))
    with dbc.SessionLocal() as s:
        n = s.execute(text("delete from planning_scenarios where id=:i and client_id=:c"), {"i": str(scenario_id), "c": str(client_id)}).rowcount
        s.commit()
    if not n:
        raise HTTPException(404, "Scenario not found.")
    return {"deleted": True}


# Kartu dan grafik "Budget" di Overview: anggaran s.d. bulan tertentu.
overview_router = APIRouter(prefix="/api/v1/overview", tags=["planning-budget-v1"])


def rencana(a: Dict[str, Any]) -> Dict[str, float]:
    """Rencana setahun; rumus yang sama dengan planOf di frontend (budgetBridge.ts)."""
    pendapatan = a["base_revenue"] * (1 + a["revenue_growth_pct"] / 100)
    cogs, opex = pendapatan * a["cogs_pct"] / 100, a["base_opex"] * (1 + a["opex_growth_pct"] / 100)
    ebitda = pendapatan - cogs - opex
    sebelum_pajak = ebitda - a["interest_expense"]
    return {"revenue": pendapatan, "cogs": cogs, "grossProfit": pendapatan - cogs, "operatingExpenses": opex, "ebitda": ebitda,
            "netProfit": sebelum_pajak - max(0.0, sebelum_pajak) * a["tax_rate_pct"] / 100}


@overview_router.get("/getFinancialBudget", summary="Anggaran s.d. bulan tertentu untuk Overview")
def anggaran_overview(client_id: UUID = Query(...), tahun: Optional[int] = Query(None, ge=1900, le=9998), bulan_sampai: int = Query(12, ge=0, le=12),
                      u: Dict[str, Any] = Depends(get_current_user_v1)):
    a = ambil(client_id, _tahun(tahun), u)["assumption"]
    if a is None:
        return {"ada_data": False}
    return {"ada_data": True, **{k: round(v * bulan_sampai / 12, 2) for k, v in rencana(a).items()}}
