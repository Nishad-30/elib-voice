from rest_framework import serializers
from django.contrib.auth.password_validation import validate_password
from .models import User, UserProfile, UserDailyLogin, GENRE_CHOICES, GENDER_CHOICES


class UserProfileSerializer(serializers.ModelSerializer):
    preferred_genres_list = serializers.SerializerMethodField()

    class Meta:
        model  = UserProfile
        fields = ["age", "gender", "preferred_genres", "preferred_genres_list",
                  "bio", "avatar", "created_at", "updated_at"]

    def get_preferred_genres_list(self, obj):
        return obj.get_genres_list()


class UserSerializer(serializers.ModelSerializer):
    profile = UserProfileSerializer(read_only=True)

    class Meta:
        model  = User
        fields = ["id", "username", "email", "first_name", "last_name",
                  "voice_enrolled", "profile_completed", "is_admin_user", "is_superuser",
                  "profile", "created_at"]
        read_only_fields = ["id", "voice_enrolled", "profile_completed",
                            "is_admin_user", "is_superuser", "created_at"]


class SignupSerializer(serializers.ModelSerializer):
    """Used on the Sign Up page (SUP)."""
    password  = serializers.CharField(write_only=True, validators=[validate_password])
    password2 = serializers.CharField(write_only=True)

    class Meta:
        model  = User
        fields = ["username", "email", "first_name", "last_name", "password", "password2"]

    def validate(self, data):
        if data["password"] != data["password2"]:
            raise serializers.ValidationError({"password": "Passwords do not match."})
        return data

    def create(self, validated_data):
        validated_data.pop("password2")
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        # Auto-create empty profile
        UserProfile.objects.create(user=user)
        return user


class CompleteProfileSerializer(serializers.ModelSerializer):
    """Fills age, gender, genres after first signup (UP page)."""
    preferred_genres = serializers.ListField(
        child=serializers.ChoiceField(choices=[g[0] for g in GENRE_CHOICES]),
        write_only=True
    )

    class Meta:
        model  = UserProfile
        fields = ["age", "gender", "preferred_genres", "bio"]

    def update(self, instance, validated_data):
        genres = validated_data.pop("preferred_genres", [])
        instance.set_genres_list(genres)
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        instance.save()
        # Mark profile as completed on the User
        instance.user.profile_completed = True
        instance.user.save(update_fields=["profile_completed"])
        return instance
