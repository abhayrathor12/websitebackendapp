from rest_framework import serializers
from .models import Blog,Contact, MasterClassRegistration

class BlogSerializer(serializers.ModelSerializer):
    tags = serializers.SerializerMethodField()
    
    class Meta:
        model = Blog
        fields = '__all__'
    
    def get_tags(self, obj):
        return obj.tags.split(',')


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contact
        fields = '__all__'
        
from rest_framework import serializers
from .models import WebinarRegistration

class WebinarRegistrationSerializer(serializers.ModelSerializer):
    class Meta:
        model = WebinarRegistration
        fields = "__all__"
        
        
import json

from rest_framework import serializers
from .models import IdeathonRegistration


class IdeathonRegistrationSerializer(serializers.ModelSerializer):

    class Meta:
        model = IdeathonRegistration
        fields = "__all__"

    def validate_focus_areas(self, value):
        """
        React is sending:
        JSON.stringify(form.focusAreas)

        Convert string -> list
        """

        if isinstance(value, str):
            try:
                value = json.loads(value)
            except Exception:
                raise serializers.ValidationError(
                    "Invalid focus areas."
                )

        return value
    
    
# serializers.py

from rest_framework import serializers
from .models import MasterClassRegistration


class MasterClassRegistrationSerializer(serializers.ModelSerializer):
    class Meta:
        model = MasterClassRegistration
        fields = [
            "id", "name", "email", "phone",
            "company_email", "pin_code", "company_name",  # optional
            "payment_status", "payment_id", "order_id", "amount", "paid_at", "created_at",
        ]
        read_only_fields = ["id", "payment_status", "payment_id", "order_id", "amount", "paid_at", "created_at"]

    def validate_pin_code(self, value):
        value = (value or "").strip()
        if value and not (value.isdigit() and len(value) == 6):
            raise serializers.ValidationError("Pin code must be 6 digits.")
        return value