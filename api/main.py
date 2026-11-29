import os
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from datos import cargar, recorrido, senales

app = FastAPI(title="Alertas de cobranzas", version="0.1.0")

# En Render pon ALLOWED_ORIGINS con la URL del sitio estático (separadas por coma).
origenes = os.environ.get("ALLOWED_ORIGINS", "*").split(",")
app.add_middleware(CORSMiddleware, allow_origins=origenes,
                   allow_methods=["*"], allow_headers=["*"])


@app.get("/")
def raiz():
    return {"servicio": "alertas-cobranzas", "docs": "/docs"}


@app.get("/salud")
def salud():
    return {"ok": True}


@app.get("/alertas")
def alertas(
    producto: Optional[str] = None,
    riesgo: Optional[str] = Query(None, pattern="^(alto|medio|bajo)$"),
    estado: Optional[str] = Query(None, pattern="^(pendiente|contactado|resuelto)$"),
    pagina: int = Query(1, ge=1),
    por_pagina: int = Query(20, ge=1, le=100),
):
    r = [c for c in cargar()
         if (not producto or c["producto"] == producto)
         and (not riesgo or c["riesgo"] == riesgo)
         and (not estado or c["estado"] == estado)]
    r.sort(key=lambda c: c["probabilidad"], reverse=True)
    i = (pagina - 1) * por_pagina
    return {"total": len(r), "pagina": pagina, "por_pagina": por_pagina,
            "items": r[i:i + por_pagina]}


@app.get("/contrato/{id}")
def contrato(id: str):
    for c in cargar():
        if c["id"] == id:
            return {**c, "senales": senales(c), "recorrido": recorrido(c)}
    raise HTTPException(404, "Contrato no encontrado")


class Estado(BaseModel):
    id: str
    estado: str


@app.post("/estado")
def estado(e: Estado):
    if e.estado not in ("pendiente", "contactado", "resuelto"):
        raise HTTPException(400, "Estado inválido")
    for c in cargar():
        if c["id"] == e.id:
            c["estado"] = e.estado  # en memoria; se pierde al reiniciar
            return c
    raise HTTPException(404, "Contrato no encontrado")
