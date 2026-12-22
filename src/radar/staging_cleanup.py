"""Limpeza do staging em lotes. A conexão deve estar em autocommit."""

_KEYS = {
    "staging.sgs_observation": "run_id, source_series_id, data_ref",
    "staging.focus_observation": (
        "run_id, indicador, data_pesquisa, data_referencia_ano, base_calculo"
    ),
}


def delete_run(conn, table: str, run_id: str, batch_size: int = 500) -> int:
    """Apaga as linhas de um run_id; cada lote é uma transação. Retorna o total."""
    if table not in _KEYS:
        raise ValueError(f"tabela não permitida: {table}")
    if not 0 < batch_size <= 1000:
        raise ValueError("batch_size deve estar entre 1 e 1000")

    keys = _KEYS[table]
    sql = (
        f"DELETE FROM {table} WHERE ({keys}) IN "
        f"(SELECT {keys} FROM {table} WHERE run_id = %s LIMIT %s)"
    )
    total = 0
    while True:
        deleted = conn.execute(sql, (run_id, batch_size)).rowcount
        total += deleted
        if deleted < batch_size:
            return total
