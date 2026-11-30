from rest_framework import serializers

from .models import MovementKind, PaymentMethod


class OpenSessionIn(serializers.Serializer):
    register = serializers.IntegerField()
    opening_float = serializers.IntegerField(min_value=0)


class CloseSessionIn(serializers.Serializer):
    counted_amount = serializers.IntegerField(min_value=0)
    explanation = serializers.CharField(allow_blank=True, required=False, default="")


class MovementIn(serializers.Serializer):
    kind = serializers.ChoiceField(choices=MovementKind.values)
    method = serializers.ChoiceField(choices=PaymentMethod.values)
    amount = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(allow_blank=True, required=False, default="", max_length=255)
    source_ref = serializers.CharField(allow_blank=True, required=False, default="", max_length=80)


class NoteIn(serializers.Serializer):
    note = serializers.CharField(allow_blank=True, required=False, default="", max_length=255)


class CorrectionIn(serializers.Serializer):
    corrects = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=MovementKind.values)
    method = serializers.ChoiceField(choices=PaymentMethod.values)
    amount = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=255)


# --- sorties (dictionnaires simples, dates en ISO 8601 UTC) ---
def _iso(dt):
    return dt.isoformat() if dt else None


def session_out(session, summary=None):
    data = {
        "id": session.id, "shop": session.shop_id, "register": session.register_id,
        "cashier": session.cashier_id, "status": session.status,
        "opened_at": _iso(session.opened_at), "closed_at": _iso(session.closed_at),
        "version": session.version,
    }
    if summary is not None:
        data["summary"] = summary
    return data


def movement_out(m):
    return {"id": m.id, "session": m.session_id, "kind": m.kind, "method": m.method,
            "amount": m.amount, "reason": m.reason, "source_ref": m.source_ref,
            "is_correction": m.is_correction, "corrects": m.corrects_id}


def discrepancy_out(d):
    return {"session": d.session_id, "amount": d.amount, "explanation": d.explanation,
            "status": d.status, "decision_note": d.decision_note}


def correction_out(c):
    return {"id": c.id, "session": c.session_id, "corrects": c.corrects_id, "kind": c.kind,
            "method": c.method, "amount": c.amount, "reason": c.reason, "status": c.status,
            "movement": c.movement_id, "decision_note": c.decision_note}
