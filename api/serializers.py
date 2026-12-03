from __future__ import annotations

import re

from rest_framework import serializers


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class UserOutSerializer(serializers.Serializer):
    email = serializers.EmailField()
    name = serializers.CharField(allow_null=True, required=False)
    role = serializers.CharField(allow_null=True, required=False)
    markets = serializers.ListField(child=serializers.CharField(), allow_null=True, required=False)
    brands = serializers.ListField(child=serializers.CharField(), allow_null=True, required=False)
    identity_provider = serializers.CharField(allow_null=True, required=False)
    created_at = serializers.DateTimeField(allow_null=True, required=False)


class UserCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    name = serializers.CharField(required=False, allow_blank=True, default="")
    role = serializers.ChoiceField(choices=["owner", "admin", "viewer"], default="viewer")
    markets = serializers.ListField(child=serializers.CharField(), default=list)
    brands = serializers.ListField(child=serializers.CharField(), default=list)


class ChatRequestSerializer(serializers.Serializer):
    question = serializers.CharField()
    period = serializers.IntegerField(default=1, min_value=1)
    filters = serializers.DictField(
        child=serializers.ListField(child=serializers.CharField()),
        default=dict,
    )
