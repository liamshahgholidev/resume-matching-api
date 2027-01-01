from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers

from .extraction import MAX_JOB_TEXT, MAX_TEXT, DocumentError, extract_upload
from .models import Account, Analysis
from .skills import detect_skills


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=12, max_length=128, trim_whitespace=False)

    class Meta:
        model = Account
        fields = ("id", "email", "password")
        read_only_fields = ("id",)

    def validate_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        try:
            validate_password(attrs["password"], Account(email=attrs["email"]))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs

    def create(self, attrs):
        try:
            with transaction.atomic():
                return Account.objects.create_user(**attrs)
        except IntegrityError as exc:
            raise serializers.ValidationError({"email": "An account with this email already exists."}) from exc


class AccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = Account
        fields = ("id", "email")
        read_only_fields = fields


class AnalysisCreateSerializer(serializers.Serializer):
    resume_text = serializers.CharField(max_length=MAX_TEXT, required=False, write_only=True)
    resume_file = serializers.FileField(required=False, write_only=True, allow_empty_file=False)
    job_description = serializers.CharField(max_length=MAX_JOB_TEXT, write_only=True)

    def validate(self, attrs):
        text = attrs.get("resume_text")
        upload = attrs.get("resume_file")
        if bool(text) == bool(upload):
            raise serializers.ValidationError("Provide exactly one of resume_text or resume_file.")
        if upload:
            try:
                text = extract_upload(upload)
            except DocumentError as exc:
                raise serializers.ValidationError({"resume_file": str(exc)}) from None
        # Unknown dictionary terms are ignored, rather than guessed or invented.
        return {"resume_skills": detect_skills(text), "target_skills": detect_skills(attrs["job_description"])}

    def create(self, attrs):
        return Analysis.objects.create(**attrs)


class CoverageResultSerializer(serializers.Serializer):
    method = serializers.CharField()
    ontology_version = serializers.CharField()
    status = serializers.ChoiceField(choices=["scored", "no_recognized_target_skills"])
    skill_coverage_percent = serializers.FloatField(allow_null=True)
    matched_count = serializers.IntegerField()
    target_skill_count = serializers.IntegerField()
    matched_skills = serializers.ListField(child=serializers.CharField())
    missing_skills = serializers.ListField(child=serializers.CharField())
    note = serializers.CharField()


class AnalysisSerializer(serializers.ModelSerializer):
    result = CoverageResultSerializer(read_only=True, allow_null=True)

    class Meta:
        model = Analysis
        fields = ("id", "status", "result", "error_code", "attempt", "created_at", "updated_at")
        read_only_fields = fields

    def to_representation(self, instance):
        # Avoid running nested serializer on the empty initial JSON object.
        result = instance.result
        data = {field: self.fields[field].to_representation(getattr(instance, field))
                for field in self.Meta.fields if field != "result"}
        data["result"] = CoverageResultSerializer(result).data if result else None
        return data
