from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.serializers import TokenBlacklistSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenBlacklistView, TokenObtainPairView, TokenRefreshView

from .models import Analysis
from .serializers import AccountSerializer, AnalysisCreateSerializer, AnalysisSerializer, RegisterSerializer
from .services import retry_analysis
from .tasks import enqueue


class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth"


class LoginView(TokenObtainPairView):
    throttle_scope = "auth"


class RefreshView(TokenRefreshView):
    throttle_scope = "auth"


class OwnedTokenBlacklistSerializer(TokenBlacklistSerializer):
    def validate(self, attrs):
        token = RefreshToken(attrs["refresh"])
        user = self.context["request"].user
        if str(token.get(api_settings.USER_ID_CLAIM)) != str(getattr(user, api_settings.USER_ID_FIELD)):
            raise PermissionDenied("Refresh token belongs to another account.")
        return super().validate(attrs)


class LogoutView(TokenBlacklistView):
    authentication_classes = [JWTAuthentication]
    serializer_class = OwnedTokenBlacklistSerializer
    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "auth"


class MeView(generics.RetrieveAPIView):
    serializer_class = AccountSerializer

    def get_object(self):
        return self.request.user


class OwnedAnalyses:
    serializer_class = AnalysisSerializer
    lookup_field = "pk"

    def get_queryset(self):
        return Analysis.objects.filter(owner=self.request.user)


class AnalysisListCreate(OwnedAnalyses, generics.ListCreateAPIView):
    parser_classes = (JSONParser, MultiPartParser, FormParser)
    def get_throttles(self):
        self.throttle_scope = "analysis" if self.request.method == "POST" else None
        return super().get_throttles()

    @extend_schema(request=AnalysisCreateSerializer, responses={202: AnalysisSerializer})
    def post(self, request, *args, **kwargs):
        serializer = AnalysisCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            job = serializer.save(owner=request.user)
            transaction.on_commit(lambda: enqueue(job.pk))
        return Response(AnalysisSerializer(job).data, status=status.HTTP_202_ACCEPTED)


class AnalysisDetail(OwnedAnalyses, generics.RetrieveDestroyAPIView):
    pass


class AnalysisRetry(OwnedAnalyses, generics.GenericAPIView):
    throttle_scope = "analysis"

    @extend_schema(request=None, responses={202: AnalysisSerializer, 409: None})
    def post(self, request, pk):
        with transaction.atomic():
            outcome = retry_analysis(pk, request.user.pk)
            if outcome is None:
                raise NotFound()
            if not outcome:
                return Response({"detail": "Only failed jobs can be retried."}, status=status.HTTP_409_CONFLICT)
            transaction.on_commit(lambda: enqueue(pk))
            job = self.get_queryset().get(pk=pk)
        return Response(AnalysisSerializer(job).data, status=status.HTTP_202_ACCEPTED)
