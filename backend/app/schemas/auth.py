from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.app.auth.password_policy import validate_password


class RegisterRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=150)
    email: str = Field(min_length=3, max_length=320)
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=12, max_length=256)

    @field_validator("organization_name", "full_name")
    @classmethod
    def validate_non_blank_text(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("Must contain at least 2 non-whitespace characters")
        return stripped

    @model_validator(mode="after")
    def validate_password_policy(self):
        validate_password(
            self.password,
            email=self.email,
            organization_name=self.organization_name,
            full_name=self.full_name,
        )
        return self


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    organization_id: int | None = Field(default=None, gt=0)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=1)
    logout_all: bool = False


class SwitchOrganizationRequest(BaseModel):
    organization_id: int = Field(gt=0)
    # Optional so browser clients can keep relying on the HttpOnly cookie and
    # API clients can present the token they want rotated out.
    refresh_token: str | None = Field(default=None, min_length=1)


class OrganizationMembershipResponse(BaseModel):
    organization_id: int
    organization_name: str
    organization_slug: str
    role: str


class UserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    organization_id: int
    role: str
    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse
