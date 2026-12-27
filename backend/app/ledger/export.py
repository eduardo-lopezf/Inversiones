"""Exportación CSV: una fila por partida, sin celdas que una hoja de cálculo pueda ejecutar."""

import csv
import io
import uuid

from app.ledger.schemas import TransactionOut

COLUMNS = [
    "movimiento_id", "fecha_operacion", "fecha_liquidacion", "cuenta", "tipo", "clase", "categoria", "mercado",
    "ticker", "titulos", "moneda", "importe", "costo_inicial", "tipo_cambio", "fecha_tipo_cambio",
    "fuente_tipo_cambio", "split_de", "split_a", "revierte_a", "sustituye_a", "contrato",
    "fecha_programada", "orden", "nota",
]


def safe(text: str | None) -> str:
    text = text or ""
    return f"'{text}" if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text


def to_csv(transactions: list[TransactionOut], aliases: dict[uuid.UUID, str]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for t in transactions:
        # model_dump serializa los decimales como texto exacto
        row = t.model_dump(mode="json")
        for leg in row["legs"]:
            writer.writerow([
                row["id"], row["trade_date"], row["settlement_date"], safe(aliases[t.account_id]), row["type"],
                leg["kind"], leg["category"], leg["market"], safe(leg["ticker"]), leg["quantity"], leg["currency"],
                leg["amount"], leg["cost_amount"], row["fx_to_base"], row["fx_date"], safe(row["fx_source"]),
                row["split_from"], row["split_to"], row["reverses_id"], row["replaces_id"],
                safe(row["contract_alias"]), row["scheduled_date"], row["order_id"], safe(row["note"]),
            ])
    # La marca inicial hace que Excel reconozca los acentos
    return "\ufeff" + out.getvalue()
