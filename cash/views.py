import uuid

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import serializers as S
from . import services
from .exceptions import InvalidInput, ServiceError
from .models import CashDiscrepancy, DecisionStatus


def _valid(serializer_class, data):
    ser = serializer_class(data=data)
    if not ser.is_valid():
        raise InvalidInput("; ".join(f"{k}: {' '.join(map(str, v))}" for k, v in ser.errors.items()))
    return ser.validated_data


class CashAPIView(APIView):
    """Authentification par session (CSRF actif sur les écritures)."""
    permission_classes = (IsAuthenticated,)
    def handle_exception(self, exc):
        if isinstance(exc, ServiceError):
            rid = self.request.headers.get("X-Request-ID") or f"req-{uuid.uuid4().hex[:8]}"
            return Response({"code": exc.code, "message": exc.message, "request_id": rid},
                            status=exc.http_status)
        return super().handle_exception(exc)


class SessionListCreate(CashAPIView):
    def get(self, request):
        return Response([S.session_out(s) for s in services.list_sessions(request.user)])

    def post(self, request):
        d = _valid(S.OpenSessionIn, request.data)
        session = services.open_session(request.user, d["register"], d["opening_float"])
        return Response(S.session_out(session, services.summary(session)), status=status.HTTP_201_CREATED)


class SessionDetail(CashAPIView):
    def get(self, request, pk):
        session, _ = services.get_session(request.user, pk)
        out = S.session_out(session, services.summary(session))
        disc = CashDiscrepancy.objects.filter(session=session).first()
        out["discrepancy"] = S.discrepancy_out(disc) if disc else None
        return Response(out)


class SessionClose(CashAPIView):
    def post(self, request, pk):
        d = _valid(S.CloseSessionIn, request.data)
        session = services.close_session(request.user, pk, d["counted_amount"], d["explanation"])
        return Response(S.session_out(session, services.summary(session)))


class SessionMovements(CashAPIView):
    def post(self, request, pk):
        d = _valid(S.MovementIn, request.data)
        movement, created = services.record_movement(
            request.user, pk, d["kind"], d["method"], d["amount"], d["reason"], d["source_ref"],
            idempotency_key=request.headers.get("Idempotency-Key"))
        return Response(S.movement_out(movement),
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class DiscrepancyApprove(CashAPIView):
    def post(self, request, pk):
        d = _valid(S.NoteIn, request.data)
        return Response(S.discrepancy_out(
            services.decide_discrepancy(request.user, pk, DecisionStatus.APPROVED, d["note"])))


class DiscrepancyReject(CashAPIView):
    def post(self, request, pk):
        d = _valid(S.NoteIn, request.data)
        return Response(S.discrepancy_out(
            services.decide_discrepancy(request.user, pk, DecisionStatus.REJECTED, d["note"])))


class SessionCorrections(CashAPIView):
    def post(self, request, pk):
        d = _valid(S.CorrectionIn, request.data)
        corr = services.request_correction(request.user, pk, d["corrects"], d["kind"],
                                           d["method"], d["amount"], d["reason"])
        return Response(S.correction_out(corr), status=status.HTTP_201_CREATED)


class CorrectionApprove(CashAPIView):
    def post(self, request, pk):
        d = _valid(S.NoteIn, request.data)
        return Response(S.correction_out(
            services.decide_correction(request.user, pk, DecisionStatus.APPROVED, d["note"])))


class CorrectionReject(CashAPIView):
    def post(self, request, pk):
        d = _valid(S.NoteIn, request.data)
        return Response(S.correction_out(
            services.decide_correction(request.user, pk, DecisionStatus.REJECTED, d["note"])))
