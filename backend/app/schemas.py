import re
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

RightsStatus = Literal["allowed", "needs_permission", "not_allowed", "unknown"]
VideoQuality = Literal["high", "medium", "low"]
BackgroundStyle = Literal["emerald", "midnight", "sand", "mosque"]
PublishingMode = Literal["manual", "direct"]
PrivacyLevel = Literal["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY"]


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=6, max_length=200)

    @field_validator("email")
    @classmethod
    def valid_email_shape(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value) and not re.match(r"^[^@\s]+@[^@\s]+$", value):
            raise ValueError("صيغة البريد الإلكتروني غير صالحة")
        return value


class ReciterCreate(BaseModel):
    name_ar: str = Field(min_length=2, max_length=160)
    name_en: str = Field(default="", max_length=160)
    slug: str | None = Field(default=None, max_length=120)
    audio_source: Literal["alquran_cloud", "everyayah"] | None = None
    source_edition: str | None = Field(default=None, max_length=120)
    priority: int = Field(default=0, ge=0, le=100)
    is_active: bool = True

    @field_validator("source_edition")
    @classmethod
    def normalize_edition(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if len(value) > 120 or any(c in value for c in " /\\?#&"):
            raise ValueError("معرّف المصدر غير صالح")
        return value

    @model_validator(mode="after")
    def source_pair(self):
        if bool(self.audio_source) != bool(self.source_edition):
            raise ValueError("يجب تحديد نوع المصدر ومعرّف المصدر معًا، أو تركهما فارغين")
        return self


class ReciterUpdate(BaseModel):
    name_ar: str | None = Field(default=None, min_length=2, max_length=160)
    name_en: str | None = Field(default=None, max_length=160)
    priority: int | None = Field(default=None, ge=0, le=100)
    is_active: bool | None = None
    audio_source: Literal["alquran_cloud", "everyayah"] | None = None
    source_edition: str | None = Field(default=None, max_length=120)
    clear_source: bool = False

    @field_validator("source_edition")
    @classmethod
    def normalize_edition(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if len(value) > 120 or any(c in value for c in " /\\?#&"):
            raise ValueError("معرّف المصدر غير صالح")
        return value


class RightsUpdate(BaseModel):
    status: RightsStatus
    rights_holder_name: str = Field(default="", max_length=200)
    obtained_at: date | None = None
    license_type: str = Field(default="", max_length=120)
    evidence_url: str = Field(default="", max_length=1000)
    notes: str = Field(default="", max_length=2000)


class AgentSettings(BaseModel):
    daily_count: int = Field(default=1, ge=1, le=5)
    min_duration: int = Field(default=15, ge=15, le=30)
    max_duration: int = Field(default=30, ge=15, le=30)
    publish_time: str = Field(default="20:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: Literal["Asia/Riyadh"] = "Asia/Riyadh"
    preferred_reciter_ids: list[UUID] = Field(default_factory=list)
    discovery_surahs: list[int] = Field(default_factory=lambda: [1, 55, 67, 78, 93, 99])
    video_quality: VideoQuality = "high"
    background_style: BackgroundStyle = "emerald"
    publishing_mode: PublishingMode = "manual"
    tiktok_privacy_level: PrivacyLevel = "SELF_ONLY"
    discovery_enabled: bool = True
    auto_prepare: bool = True
    prep_lead_minutes: int = Field(default=45, ge=10, le=240)
    processing_max_attempts: int = Field(default=2, ge=1, le=4)
    show_ayah_text: bool = True

    @model_validator(mode="after")
    def validate_ranges(self):
        if self.min_duration > self.max_duration:
            raise ValueError("الحد الأدنى للمدة يجب ألا يتجاوز الحد الأعلى")
        cleaned = []
        for n in self.discovery_surahs:
            if n < 1 or n > 114:
                raise ValueError("رقم السورة يجب أن يكون بين 1 و114")
            if n not in cleaned:
                cleaned.append(n)
        if not cleaned:
            raise ValueError("اختر سورة واحدة على الأقل للاكتشاف")
        if len(cleaned) > 12:
            raise ValueError("يمكن اختيار 12 سورة كحد أقصى للاكتشاف")
        self.discovery_surahs = cleaned
        return self


class SettingsPatch(BaseModel):
    daily_count: int | None = Field(default=None, ge=1, le=5)
    min_duration: int | None = Field(default=None, ge=15, le=30)
    max_duration: int | None = Field(default=None, ge=15, le=30)
    publish_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: Literal["Asia/Riyadh"] | None = None
    preferred_reciter_ids: list[UUID] | None = None
    discovery_surahs: list[int] | None = None
    video_quality: VideoQuality | None = None
    background_style: BackgroundStyle | None = None
    publishing_mode: PublishingMode | None = None
    tiktok_privacy_level: PrivacyLevel | None = None
    discovery_enabled: bool | None = None
    auto_prepare: bool | None = None
    prep_lead_minutes: int | None = Field(default=None, ge=10, le=240)
    processing_max_attempts: int | None = Field(default=None, ge=1, le=4)
    show_ayah_text: bool | None = None


class DiscoveryRequest(BaseModel):
    surah_numbers: list[int] = Field(min_length=1, max_length=5)
    reciter_ids: list[UUID] | None = None
    trigger: str = "manual"

    @field_validator("surah_numbers")
    @classmethod
    def valid_surahs(cls, value: list[int]) -> list[int]:
        cleaned = []
        for n in value:
            if n < 1 or n > 114:
                raise ValueError("رقم السورة يجب أن يكون بين 1 و114")
            if n not in cleaned:
                cleaned.append(n)
        return cleaned


class SourceToggle(BaseModel):
    is_enabled: bool


class ScheduleReschedule(BaseModel):
    scheduled_for_local: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")


class ApproveRequest(BaseModel):
    confirmed: bool
    privacy_level: PrivacyLevel | None = None


class SourceAudioRequest(BaseModel):
    pass
