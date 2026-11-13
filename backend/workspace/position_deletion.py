"""Reversible removal of an erroneous holding; preserve related history for restore."""

from backend.storage.sqlite_store import SHARED_DB, connect, get_position, utc_now


def set_deleted(position_id, deleted):
    with connect(SHARED_DB) as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        row = get_position(position_id, conn, include_deleted=True)
        if not row:
            return {"error": "找不到部位"}, 404
        if bool(row.get("deleted_at")) != deleted:
            now = utc_now()
            conn.execute(
                "UPDATE positions SET deleted_at=?,updated_at=? WHERE id=?",
                (now if deleted else None, now, position_id),
            )
        row = get_position(position_id, conn, include_deleted=True)
        from backend.workspace.workspace_projection import manual_record

        return {
            "deleted" if deleted else "restored": position_id,
            "item": manual_record("positions", row),
        }, 200
