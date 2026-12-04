"""Categories: list, add, rename, hide/show."""

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select

from pfos.db.models import Category
from pfos.db.session import session_scope

router = APIRouter(prefix="/settings/categories")


@router.post("/add")
async def add(request: Request):
    f = await request.form()
    name = (f.get("name") or "").strip()
    parent = f.get("parent_id") or ""
    kind = f.get("kind") or "expense"
    if not name:
        return RedirectResponse("/settings/categories?error=Enter+a+name.", status_code=303)
    with session_scope() as s:
        parent_obj = s.get(Category, int(parent)) if parent.isdigit() else None
        if parent_obj:
            kind = parent_obj.kind
        exists = s.scalar(
            select(Category).where(Category.name == name, Category.parent_id == (parent_obj.id if parent_obj else None))
        )
        if exists:
            return RedirectResponse("/settings/categories?error=That+category+already+exists.", status_code=303)
        top = s.scalar(select(func.max(Category.sort_order))) or 0
        s.add(Category(name=name, kind=kind, parent_id=parent_obj.id if parent_obj else None, sort_order=top + 1))
    return RedirectResponse("/settings/categories?msg=Category+added.", status_code=303)


@router.post("/{cid}/rename")
async def rename(request: Request, cid: int):
    name = ((await request.form()).get("name") or "").strip()
    if not name:
        return RedirectResponse("/settings/categories?error=Enter+a+name.", status_code=303)
    with session_scope() as s:
        c = s.get(Category, cid)
        if c:
            c.name = name
    return RedirectResponse("/settings/categories?msg=Renamed.", status_code=303)


@router.post("/{cid}/toggle")
def toggle(cid: int):
    with session_scope() as s:
        c = s.get(Category, cid)
        if c:
            c.is_hidden = not c.is_hidden
    return RedirectResponse("/settings/categories", status_code=303)
