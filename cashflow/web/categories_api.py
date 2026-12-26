"""REST kategori untuk halaman Setting. Setiap perubahan dijawab dengan daftar terbaru."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StrictBool, StrictStr, ValidationError

from cashflow import categories, ledger
from cashflow.web.api import authed, mutating

router = APIRouter(prefix="/api/categories")


class AddBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: StrictStr


class ChangeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: StrictStr | None = None
    active: StrictBool | None = None


async def _read(request: Request, model: type[BaseModel], problem: str) -> dict:
    """Isian yang dikirim saja. Badan kosong, salah bentuk, atau bernilai null dijawab satu kalimat."""
    try:
        data = model.model_validate(await request.json()).model_dump(exclude_unset=True)
    except (ValueError, RecursionError):   # ValidationError turunan ValueError
        data = {}
    if not data or None in data.values():
        raise HTTPException(422, problem)
    return data


async def _read_add(request: Request) -> dict:
    return await _read(request, AddBody, "Isi permintaan harus berupa nama kategori")


async def _read_change(request: Request) -> dict:
    return await _read(request, ChangeBody, "Isi permintaan harus berupa nama kategori atau status aktifnya")


def _id(category_id: str) -> int:
    if not re.fullmatch(r"[0-9]{1,9}", category_id):
        raise HTTPException(404, "Kategori tidak ditemukan")
    return int(category_id)


def _save(request: Request, action) -> dict:
    with request.app.state.session_factory() as s:
        try:
            action(s)
        except ledger.NotFound as e:
            raise HTTPException(404, str(e)) from None
        except categories.InUse as e:   # turunan ValueError, jadi ditangkap lebih dulu
            raise HTTPException(409, str(e)) from None
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        s.commit()
        return {"items": categories.listing(s)}


@router.get("", dependencies=authed)
def get_categories(request: Request):
    with request.app.state.session_factory() as s:
        return {"items": categories.listing(s)}


@router.post("", status_code=201, dependencies=mutating)
def post_category(request: Request, body: dict = Depends(_read_add)):
    return _save(request, lambda s: categories.add(s, body["name"]))


@router.put("/{category_id}", dependencies=mutating)
def put_category(category_id: str, request: Request, body: dict = Depends(_read_change)):
    key = _id(category_id)
    return _save(request, lambda s: categories.change(s, key, **body))


@router.delete("/{category_id}", dependencies=mutating)
def delete_category(category_id: str, request: Request):
    key = _id(category_id)
    return _save(request, lambda s: categories.delete(s, key))
